.pragma library

// Normalized candles: bucket start, low, high, open, close, base asset volume.
// The first price is the oldest open. Only the last candle can be partial.
function assets(raw) {
    const registry = JSON.parse(raw)
    for (const key of Object.keys(registry)) {
        const item = registry[key]
        if (!/^[A-Z0-9]{2,10}$/.test(key) || !item || !Number.isInteger(item.decimals)
            || item.decimals < 0 || item.decimals > 8) delete registry[key]
    }
    return registry
}

function isFuture(end, nowSeconds) {
    return end > nowSeconds + 60
}

function isStale(end, nowMs) {
    return isFuture(end, nowMs/1000) || nowMs - end*1000 >= 900000
}

function read(raw, now, symbol = "BTC", decimals = 0, period = "24H") {
    if (!raw || raw.length > 100000) return null
    let data
    try { data = JSON.parse(raw) } catch (_) { return null }
    if (!data || !Number.isInteger(data.end) || isFuture(data.end, now)
        || !Array.isArray(data.bars) || (data.period === undefined ? "24H" : data.period) !== period) return null
    // Only the original BTC cache predates the symbol field.
    if ((data.symbol === undefined ? "BTC" : data.symbol) !== symbol) return null
    // Older snapshots were exclusively from Coinbase.
    const exchange = data.exchange === undefined ? "Coinbase" : data.exchange
    if (!["Coinbase", "Kraken", "Bitstamp"].includes(exchange)) return null
    const spec = {"1H":[60,60,60], "24H":[300,288,900], "7D":[3600,168,7200],
                  "30D":exchange === "Kraken" ? [14400,180,43200] : [21600,120,43200]}[period]
    if (!spec || data.bars.length !== spec[1]) return null
    const step = spec[0], bucketSize = spec[2]
    const bars = data.bars, rows = [], candles = []
    let lastTradeEnd = null
    for (let i = 0; i < bars.length; ++i) {
        const b = bars[i]
        if (!Array.isArray(b) || b.length !== 6 || !b.every(Number.isFinite)
            || !Number.isInteger(b[0]) || b[0] <= 0 || b[0] % step
            || (i && b[0] !== bars[i-1][0] + step)
            || b[1] <= 0 || b[2] >= 1e10 || b[1] > Math.min(b[3], b[4])
            || b[2] < Math.max(b[3], b[4]) || b[5] < 0 || b[5] >= 1e10) return null
        if (b[5] > 0) lastTradeEnd = b[0] + step
        if (!i) rows.push([b[0], b[3]])
        const end = i === bars.length-1 ? data.end : b[0]+step
        if (end < b[0] || end > b[0]+step) return null
        if (end === b[0]) rows.pop()
        rows.push([end, b[4]])
        // Group by UTC intervals, keeping both partial edge buckets.
        const bucket = Math.floor(b[0] / bucketSize) * bucketSize
        let c = candles[candles.length-1]
        if (!c || c[0] !== bucket) candles.push([bucket, ...b.slice(1)])
        else {
            c[1] = Math.min(c[1], b[1])
            c[2] = Math.max(c[2], b[2])
            c[4] = b[4]
            c[5] += b[5]
        }
    }
    // Match quotes.read_cache at capture time, even when replaying offline.
    if (lastTradeEnd === null || data.end - lastTradeEnd >= 300) return null
    let hi = 0, lo = 0
    for (let i = 1; i < rows.length; i++) {
        if (rows[i][1] > rows[hi][1]) hi = i
        if (rows[i][1] < rows[lo][1]) lo = i
    }
    const last = data.end
    const span = last - rows[0][0]
    if (span < (bars.length-1)*step || span > bars.length*step) return null
    const price = rows[rows.length-1][1]
    const high = rows[hi][1], low = rows[lo][1]
    const range = Math.max(high - low, 0.001 * price)
    const points = rows.map(p => [(p[0] - rows[0][0]) / span,
                                   0.5 + ((high + low) / 2 - p[1]) / range])
    return {symbol, period, bucketSize, exchange, decimals, candles, baseline: rows[0][1], points, price, high, low, hi, lo, end: last, span,
            highAt: rows[hi][0], lowAt: rows[lo][0],
            change: (price / rows[0][1] - 1) * 100}
}

// Match shared timestamps. Trim the outgoing tail at the new left edge
// and grow incoming samples from the previous tip, without shifting peaks.
function tween(a, b) {
    if (!a || a.symbol !== b.symbol || a.period !== b.period || b.end < a.end || b.end - a.end > 1800) return null
    const left = Math.min(1, Math.max(0, (b.end - b.span - a.end + a.span) / a.span))
    const times = [left, 1]
    for (const p of a.points) if (p[0] > left) times.push(p[0])
    for (const p of b.points) times.push((p[0]*b.span + b.end - b.span - a.end + a.span)/a.span)
    times.sort((x,y) => x-y)
    function sampler(pts) {
        let i = 1
        return x => {
            while (i < pts.length-1 && pts[i][0] < x) i++
            const l = pts[i-1], r = pts[i]
            return l[1] + (r[1]-l[1]) * Math.min(1, Math.max(0, (x-l[0])/(r[0]-l[0])))
        }
    }
    const oldY = sampler(a.points), newY = sampler(b.points)
    const pairs = []
    for (let i=0; i<times.length; i++) {
        if (i && times[i]-times[i-1] < 0.000001) continue
        const x = Math.min(1,times[i])
        const u = Math.max(0, Math.min(1,(times[i]*a.span + a.end-a.span - b.end+b.span)/b.span))
        pairs.push([x,oldY(x),u,newY(u)])
    }
    return pairs
}

function money(value, quote) {
    const parts = value.toFixed(quote ? quote.decimals : 0).split(".")
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",")
    return parts.join(".")
}

// A monotone Hermite segment passes through every sample. Horizontal
// tangents at turning points keep the rendered highs and lows exact.
function smooth(points) {
    if (points.length < 3) return points
    const curve = [points[0]]
    let slope = 0
    for (let i=1; i<points.length; i++) {
        const a = points[i-1], b = points[i], c = points[i+1]
        const dx = b.x - a.x, dy = b.y - a.y
        if (dx <= .0001) {
            if (Math.abs(dy) > .0001) curve.push(b)
            slope = 0
            continue
        }
        const secant = dy/dx
        const after = c && c.x > b.x ? (c.y-b.y)/(c.x-b.x) : 0
        const nextSlope = secant*after > 0 ? 2*secant*after/(secant+after) : 0
        const steps = Math.max(2,Math.min(8,Math.ceil(dx/1.6)))
        for (let j=1; j<steps; j++) {
            const t = j/steps, u = 1-t
            const y = a.y + dy*t*t*(3-2*t) + dx*t*u*(slope*u-nextSlope*t)
            curve.push(Qt.point(a.x+dx*t, y))
        }
        curve.push(b)
        slope = nextSlope
    }
    return curve
}

function longPeriod(q) {
    return q && (q.period === "7D" || q.period === "30D")
}
function extremeTime(q, at) {
    return Qt.formatDateTime(new Date(at*1000), longPeriod(q) ? "dd.MM HH:mm" : "HH:mm")
}
