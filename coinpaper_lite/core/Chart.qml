pragma ComponentBehavior: Bound
import QtQuick
import "Market.js" as Market
import "Draft.js" as Draft
import "Colors.js" as Colors

Item {
    id: view
    required property string mode
    property var quote
    property real now
    property var city: null
    property string staleText
    property bool centerQuoteTime: false
    property bool motion
    readonly property bool zen: mode === "Zen"
    readonly property bool land: mode === "Landscape"
    readonly property bool blue: mode === "Blueprint"
    readonly property bool term: mode === "Terminal"
    readonly property bool portrait: width < height
    readonly property real u: Math.min(height, width * .96)
    readonly property real edge: width * (portrait ? .074 : .06)
    readonly property real plotTop: height * (zen ? .58 : land ? .37 : term ? .373 : .385)
    readonly property real depth: height * (zen ? .22 : land ? .305 : term ? .31 : .355)
    readonly property real span: width - 2*edge
    readonly property bool stale: !!quote && Market.isStale(quote.end, now)
    readonly property string mono: "JetBrainsMono Nerd Font"
    readonly property string sans: "Adwaita Sans"
    property var old: null
    property var pairs: null
    property real t: 1
    property real trend: 0
    readonly property var beaconColors: land ? Colors.beacon(old ? old.change : trend, trend, t) : null
    readonly property color accentTarget: zen ? "#c7a773" : land ? beaconColors.text
        : blue ? (trend >= 0 ? "#65eaff" : "#ff996d") : (trend >= 0 ? "#58dcb2" : "#ff796e")
    property color accent: accentTarget
    ColorAnimation {
        id: accentAnim
        target: view
        property: "accent"
        duration: 1300
    }
    readonly property string pair: quote ? quote.symbol + " / USD" : ""
    readonly property string delta: quote ? (quote.change < 0 ? "−" : "+") + Math.abs(quote.change).toFixed(2) + "%" : ""
    readonly property real amount: quote ? (old && t < 1 ? old.price*(1-t) + quote.price*t : quote.price) : 0
    property var last: null
    function redraw() {
        if (plot.item) plot.item.requestPaint()
    }
    function finishSlide() {
        slide.stop()
        t = 1
        pairs = null
        redraw()
    }
    onQuoteChanged: {
        if (!quote) return
        slide.stop()
        old = last
        last = quote
        pairs = motion ? Market.tween(old, quote) : null
        if (pairs) {
            t = 0
            slide.started = Date.now()
            slide.start()
        } else t = 1
        trend = quote.change
        redraw()
    }
    onAccentTargetChanged: updateAccent()
    onMotionChanged: {
        if (motion) return
        if (slide.running) finishSlide()
        accentAnim.stop()
        accent = accentTarget
    }
    function updateAccent() {
        if (motion && !!old && !land && accent !== accentTarget) {
            accentAnim.from = accent
            accentAnim.to = accentTarget
            accentAnim.restart()
        } else {
            accentAnim.stop()
            accent = accentTarget
        }
    }
    onAccentChanged: if (!land && plot && !slide.running) redraw()
    // Schedule one paint per tick, independent of the compositor's frame rate.
    // Elapsed time keeps slow frames from stretching a one-second transition.
    Timer {
        id: slide
        property double started
        interval: view.land ? 65 : 42
        repeat: true
        onTriggered: {
            const f = (Date.now()-started)/1100
            if (f >= 1 || f < 0) { view.finishSlide(); return }
            view.t = 1-Math.pow(1-f,3)
            view.redraw()
        }
    }
    function samples() {
        const f = t
        return pairs && f < 1 ? pairs.map(p =>
            Qt.point(edge+span*(p[0]+(p[2]-p[0])*f), plotTop+depth*(p[1]+(p[3]-p[1])*f)))
            : quote.points.map(p => Qt.point(edge+span*p[0],plotTop+depth*p[1]))
    }
    Rectangle {
        anchors.fill: parent
        color: view.zen ? "#0e0e0e" : view.blue ? "#092548" : view.land ? "#18243b" : "#0b1115"
    }
    Loader {
        id: plot
        anchors.fill: parent
        sourceComponent: view.land ? landscape : drawing
        Component {
            id: landscape
            LandscapeLayers { chart: view }
        }
        Component {
            id: drawing
            Canvas {
                onPaint: {
                    if (!view.quote || !width || !height) return
                    const c = getContext("2d")
                    c.reset()
                    if (view.term) { Draft.terminal(c,view); return }
                    const pts = view.samples()
                    if (view.zen) {
                        Draft.trace(c, Market.smooth(pts), view.accent, Math.max(1,view.u*.00135))
                        Draft.dot(c,pts[pts.length-1],view.u*.0037,view.accent)
                    } else Draft.blueprint(c,view,pts)
                }
                onWidthChanged: requestPaint()
                onHeightChanged: requestPaint()
            }
        }
    }

    component Type: Text {
        textFormat: Text.PlainText
        color: view.blue ? "#e4f6ff" : "#faf6ea"
        font.family: view.mono
        font.hintingPreference: Font.PreferNoHinting
        font.features: ({ "tnum": 1 })
        font.pixelSize: Math.max(11, view.u*(view.portrait ? .024 : .018))
    }
    Column {
        x: view.zen ? (view.width-width)/2 : view.edge
        y: view.height * (view.zen ? .294 : .087)
        spacing: view.u * (view.zen ? .013 : .003)
        Type {
            visible: !view.zen
            text: view.pair
            font.family: view.land ? view.sans : view.mono
            font.pixelSize: view.u*(view.portrait ? .028 : .021)
            font.letterSpacing: view.u*.004
            font.weight: Font.Medium
        }
        Type {
            x: view.zen ? (parent.width-width)/2 : -view.u*.004
            text: "$" + Market.money(view.amount,view.quote)
            font.family: view.term ? view.mono : view.sans
            font.pixelSize: view.u * (view.zen ? .081 : view.portrait ? .112 : .09)
            font.letterSpacing: view.term ? -view.u*.005 : -view.u*.002
            font.weight: view.zen ? Font.Light : view.land ? Font.Medium : Font.DemiBold
        }
        Type {
            x: view.zen ? (parent.width-width)/2 : 0
            text: (view.zen ? view.pair + "  ·  " : "") + view.delta + "  ·  " + (view.quote ? view.quote.period : "")
            font.weight: view.land ? Font.DemiBold : Font.Normal
            font.letterSpacing: view.u * .001
            color: view.accent
            font.pixelSize: Math.max(11, view.u*(view.zen ? .0165 : view.portrait ? .027 : .022))
        }
    }
    Column {
        objectName: "quoteTimeBlock"
        x: view.centerQuoteTime ? (view.width - width)/2 : view.width - view.edge - width
        y: view.height*.089
        visible: view.term || view.blue || view.stale
        spacing: view.u*.007
        Type {
            anchors.right: parent.right
            color: view.stale ? "#ffcd93" : "#c2dae6"
            font.letterSpacing: (view.term || view.blue) ? view.u*.001 : 0
            text: view.quote ? Qt.formatDateTime(new Date(view.quote.end*1000),
                        view.stale ? "dd.MM HH:mm t" : "HH:mm t") : ""
            Rectangle {
                visible: view.term
                height: view.u*.008; width: height; radius: height/2
                anchors.right: parent.left; anchors.rightMargin: view.u*.012
                anchors.verticalCenter: parent.verticalCenter
                color: view.stale ? "#ffcd93" : view.accent
            }
        }
        Type {
            anchors.right: parent.right
            visible: view.stale
            text: view.staleText
            color: "#ffcd93"
            font.pixelSize: Math.max(10, view.u*.015)
        }
    }
    Type {
        visible: view.blue
        anchors.right: parent.right
        anchors.rightMargin: view.edge
        y: view.height*.882
        text: "COINPAPER    /    FIG. 01"
        font.letterSpacing: view.u*.0024
        font.pixelSize: Math.max(10,view.u*.015)
        color: "#96c1de"
    }
}
