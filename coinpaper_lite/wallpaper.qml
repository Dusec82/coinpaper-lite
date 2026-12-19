import QtQuick
import "core"
import "core/Market.js" as Market

Stage {
    id: wallpaper
    // Static frames may be scaled by the desktop. Leave 54 px at 720p for a 48 px panel.
    exchangeBottomMargin: Math.round(height * .075)
    property string inputAssets
    property string inputRows
    property string symbol: "BTC"
    property string period: "24H"
    readonly property var catalog: inputAssets ? Market.assets(inputAssets) : ({})
    readonly property bool valid: !!quote && !!city
    readonly property bool stale: !!front.item && front.item.stale
    readonly property string sceneSymbol: front.item && front.item.quote
        ? front.item.quote.symbol : ""

    function updateQuote() {
        if (!inputRows) {
            quote = null
            return
        }
        const entry = catalog[symbol]
        if (!entry) {
            quote = null
            return
        }
        quote = Market.read(inputRows, now / 1000, symbol, entry.decimals, period)
    }
    onInputRowsChanged: updateQuote()
    onInputAssetsChanged: updateQuote()
    onNowChanged: updateQuote()
    onSymbolChanged: updateQuote()
    onPeriodChanged: updateQuote()
}
