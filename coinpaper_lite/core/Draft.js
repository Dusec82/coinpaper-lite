.pragma library
.import "Market.js" as Market

function line(c,x,y,u,v,color,size) {
    c.beginPath()
    c.moveTo(x,y)
    c.lineTo(u,v)
    c.strokeStyle = color
    c.lineWidth = size || 1
    c.stroke()
}
function dot(c,p,r,color) {
    c.beginPath()
    c.arc(p.x,p.y,r,0,Math.PI*2)
    c.fillStyle = color
    c.fill()
}
function path(c,pts) {
    c.beginPath()
    c.moveTo(pts[0].x,pts[0].y)
    for (const p of pts) c.lineTo(p.x,p.y)
}
function trace(c,pts,color,size) {
    path(c,pts)
    c.lineWidth = size
    c.lineJoin = "round"
    c.strokeStyle = color
    c.stroke()
}
function label(c,v,x,y,high,price,at) {
    const size = Math.max(10,v.u*(v.portrait ? .018 : .014))
    c.font = Math.round(size) + "px monospace"
    c.textAlign = "center"
    const tag = (high ? "HIGH  $" : "LOW  $") + Market.money(price,v.quote) + "  "
              + Market.extremeTime(v.quote, at)
    const half = c.measureText(tag).width/2
    const px = Math.max(v.edge+half, Math.min(v.width-v.edge-half,x))
    const offset = high ? -1 : 1
    line(c,x,y+offset*4,x,y+offset*size*1.3,"#7994a6")
    c.fillStyle = v.blue ? "#c9e8ff" : "#b7c8ce"
    c.fillText(tag,px,y+size*(offset*2.38+.35))
}
function reference(c,v,y) {
    c.setLineDash([4,6])
    line(c,v.edge,y,v.width-v.edge,y,"rgba(196,218,237,.43)")
    c.setLineDash([])
}
// Time buckets have partial edges. Match them by timestamp and
// interpolate both grids, including the bucket sliding off the left edge.
function candleFrame(previous, current, t, edge, span, bucketSize=900) {
    const old = previous && t < 1 ? previous : current
    const from = span/old.length, to = span/current.length
    const shift = (current[0][0]-old[0][0])/bucketSize
    const bars = [], positions = [], opacity = []
    function flat(time, price) { return [time,price,price,price,price,0] }
    for (let i=-shift; i<current.length; i++) {
        const a = old[i+shift], b = current[i]
        const start = a || flat(b[0],old[old.length-1][4])
        const end = b || flat(a[0],current[0][3])
        bars.push(t === 1 ? end : end.map((n,j) => start[j]+(n-start[j])*t))
        positions.push(edge + (i+shift+.5)*from*(1-t) + (i+.5)*to*t)
        opacity.push(!a ? t : !b ? 1-t : 1)
    }
    return {bars, positions, opacity, dx: from+(to-from)*t}
}
function terminal(c,v) {
    const q=v.quote, h=v.height, w=v.width
    const frame=candleFrame(v.old && v.old.candles,q.candles,v.t,v.edge,v.span,q.bucketSize)
    const bars=frame.bars, bw=Math.max(2,frame.dx*.57), base=h*.876
    let hi=0,lo=0,maxVolume=0
    bars.forEach((b,i) => {
        if (b[2]>bars[hi][2]) hi=i
        if (b[1]<bars[lo][1]) lo=i
        maxVolume=Math.max(maxVolume,b[5])
    })
    const ceiling=bars[hi][2],floor=bars[lo][1], range=Math.max(ceiling-floor,.001*q.price)
    const y=n => v.plotTop + v.depth*(.5+((ceiling+floor)*.5-n)/range)
    const x=i => frame.positions[i]
    const glow=c.createRadialGradient(w*.84,h*.45,0,w*.84,h*.45,w*.72)
    glow.addColorStop(0,Qt.alpha(v.accent,.068))
    glow.addColorStop(1,"transparent")
    c.fillStyle=glow
    c.fillRect(0,0,w,h)
    c.setLineDash([1,5])
    const grid="rgba(169,203,220,.19)"
    for (let i=0;i<8;i++) line(c,v.edge,h*(.31+i*.068),w-v.edge,h*(.31+i*.068),grid)
    c.font=Math.round(Math.max(10,v.u*.014))+"px monospace"
    c.fillStyle="#778d9b"
    c.textAlign="center"
    const stride = {"1H":10, "24H":12, "7D":12, "30D":10}[q.period] * (v.portrait ? 2 : 1)
    for (let i=1;i<bars.length-1;i++) {
        const d=new Date(bars[i][0]*1000)
        if (bars[i][0] % (stride*q.bucketSize) === 0) {
            line(c,x(i),h*.31,x(i),base,grid)
            c.fillText(Qt.formatDateTime(d, Market.longPeriod(q) ? "dd.MM" : "HH:mm"),x(i),base+v.u*.031)
        }
    }
    c.setLineDash([])
    const baseline = v.old ? v.old.baseline*(1-v.t)+q.baseline*v.t : q.baseline
    reference(c,v,y(baseline))
    bars.forEach((b,i) => {
        c.globalAlpha=frame.opacity[i]
        const dir=b[4]>=b[3], color=dir ? "#54d3ac" : "#f47670"
        const opening=y(b[3]),close=y(b[4])
        line(c,x(i),y(b[1]),x(i),y(b[2]),color,Math.max(1,bw*.14))
        c.fillStyle=color
        c.fillRect(x(i)-bw/2,Math.min(opening,close),bw,Math.max(1,Math.abs(opening-close)))
        c.globalAlpha=.43*frame.opacity[i]
        c.fillRect(x(i)-bw/2,base,bw,-h*.087*b[5]/Math.max(.0001,maxVolume))
        c.globalAlpha=1
    })
    label(c,v,x(hi),y(ceiling),true,ceiling,bars[hi][0])
    label(c,v,x(lo),y(floor),false,floor,bars[lo][0])
}
function blueprintMarker(v,pts,high) {
    const index = high ? v.quote.hi : v.quote.lo
    if (!v.pairs || v.t >= 1) return pts[index]
    // A tween includes timestamps from both snapshots. Follow the sample
    // carrying the label's time even when several prices are identical.
    const target = v.quote.points[index][0]
    let best = 0
    for (let i=1; i<v.pairs.length; i++) {
        if (Math.abs(v.pairs[i][2]-target) < Math.abs(v.pairs[best][2]-target)) best = i
    }
    return pts[best]
}
function blueprint(c,v,pts) {
    const w=v.width,h=v.height,u=v.u, a=v.accent
    const left=v.edge*.64,top=h*.059,right=w-left,bottom=h-top
    const end=pts[pts.length-1],r=u*.141
    const glow=c.createRadialGradient(end.x,end.y,0,end.x,end.y,Math.max(w,h)*.86)
    glow.addColorStop(0,"#155182")
    glow.addColorStop(1,"#061a37")
    c.fillStyle=glow
    c.fillRect(0,0,w,h)
    const step=Math.max(8,Math.round(u*.017))
    for (let i=0;i*step<w;i++) line(c,i*step+.5,0,i*step+.5,h,Qt.alpha("#9ed6fa",i%5 ? .042 : .103))
    for (let j=0;j*step<h;j++) line(c,0,j*step+.5,w,j*step+.5,Qt.alpha("#9ed6fa",j%5 ? .042 : .103))
    c.strokeStyle="rgba(167,212,244,.36)"
    c.strokeRect(left,top,right-left,bottom-top)
    for (const x of [left,right]) for (const y of [top,bottom]) {
        line(c,x-10,y,x+10,y,"#a0d7f0")
        line(c,x,y-10,x,y+10,"#a0d7f0")
    }
    reference(c,v,pts[0].y)
    c.save()
    path(c,pts)
    const base=h*.833
    c.lineTo(end.x,base)
    c.lineTo(pts[0].x,base)
    c.closePath()
    c.clip()
    const wash=c.createLinearGradient(0,v.plotTop,0,base)
    wash.addColorStop(0,Qt.alpha(a,.2))
    wash.addColorStop(1,Qt.alpha(a,0))
    c.fillStyle=wash
    c.fillRect(0,0,w,h)
    const hatch=c.createLinearGradient(0,v.plotTop,0,base)
    hatch.addColorStop(0,Qt.alpha(a,.39))
    hatch.addColorStop(1,Qt.alpha(a,.025))
    for(let i=-h;i<w;i+=step*.63) line(c,i,base,i+h,base-h,hatch,.75)
    c.restore()
    for (const n of [11,5,1.7]) trace(c,pts,Qt.alpha(a,n>5?.045:n>2?.16:1),n*u/864)
    for (const k of [1,.76,.19,.09]) {
        c.beginPath()
        c.arc(end.x,end.y,r*k,0,Math.PI*2)
        c.strokeStyle=Qt.alpha(a,k>.2?.42:.95)
        c.stroke()
    }
    for (let i=0;i<120;i++) {
        const angle=i*Math.PI/60, x=Math.cos(angle),y=Math.sin(angle)
        const inner=r*(i%5?.976:.92)
        line(c,end.x+r*x,end.y+r*y,end.x+inner*x,end.y+inner*y,Qt.alpha(a,.65))
    }
    line(c,end.x,end.y-r*1.17,end.x,end.y+r*1.17,Qt.alpha(a,.65))
    line(c,end.x-r*1.17,end.y,w,end.y,Qt.alpha(a,.65))
    dot(c,end,u*.005,"#fffdf1")
    const q=v.quote
    for (const high of [true,false]) {
        const p=blueprintMarker(v,pts,high)
        label(c,v,p.x,p.y,high,high?q.high:q.low,high?q.highAt:q.lowAt)
    }
}
