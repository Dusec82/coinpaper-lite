import QtQuick
import "Market.js" as Market

// Keep selection and cache validation independent of shell I/O.
Item {
    property bool refresh: true
    property var assets: ({})
    readonly property var symbols: Object.keys(assets)
    property string period: "24H"
    property string symbol: "BTC"
    // While fetching a new pair, keep the old scene intact with its original label.
    property var quote: null
    readonly property var selectedQuote: quote && quote.symbol === symbol && quote.period === period ? quote : null
    readonly property string barLabel: {
        const asset = assets[symbol]
        const glyph = asset && asset.glyph ? asset.glyph : symbol
        const q = selectedQuote
        return glyph + (q && q.symbol === symbol ? " $" + Market.money(q.price, q) : " —")
    }
    property double now: Date.now()

    function accept(raw) {
        if (symbols.indexOf(symbol) < 0) return false
        const received = Date.now()
        const next = Market.read(raw, received/1000, symbol, assets[symbol].decimals, period)
        if (!next) return false
        now = received
        // onSymbolChanged runs before selectedQuote necessarily rebinds.
        // Timestamps are comparable only within one instrument.
        if (!quote || quote.symbol !== next.symbol || quote.period !== next.period
                || next.end > quote.end || Market.isFuture(quote.end, received/1000)) quote = next
        return true
    }
    function restoreQuote(raw) {
        accept(raw)
        if (!refresh && quote && (quote.symbol !== symbol || quote.period !== period)) quote = null
    }
}
