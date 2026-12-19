pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Effects

Item {
    id: stage
    property var quote: null
    property string mode: "Aurora"
    property var city: null
    property bool motion: true
    property bool centerQuoteTime: false
    property int exchangeBottomMargin: Math.round(height * .021)
    property bool suspended: false
    property bool resuming: false
    property double sceneTime: 0
    readonly property bool animate: !!quote && motion && !suspended && !resuming
    property double now: Date.now()
    property string staleText: "STALE DATA"
    property bool ready: false
    property var front: first
    readonly property string displayed: front.name
    readonly property string displayedSymbol: front.snapshot ? front.snapshot.symbol : ""
    readonly property bool changing: fade.running
    readonly property int loaded: Number(first.active) + Number(second.active)

    property bool refocus: false
    property real elapsed: 0
    function ease(x) {
        const f = Math.max(0, Math.min(1, x))
        return f*f*(3-2*f)
    }
    // Soften the entire wallpaper before blending, then resolve the new scene.
    // The effect and its textures exist only while the transition is running.
    readonly property real softness: changing && refocus
        ? ease(elapsed/750) * ease((fade.duration-elapsed)/850) : 0
    layer.enabled: changing && refocus
    layer.effect: MultiEffect {
        autoPaddingEnabled: false
        blurEnabled: true
        blurMax: 48
        blur: stage.softness
    }

    component Slot: Loader {
        id: slot
        property string name: ""
        // The outgoing scene stays opaque, including during rapid switching.
        opacity: z === 0 ? 1 : stage.refocus
            ? stage.ease((stage.elapsed-650)/600) : stage.elapsed/fade.duration
        // A fading scene keeps its own instrument, price and chart together.
        property var snapshot: null
        active: false
        anchors.fill: parent
        sourceComponent: name === "Aurora" ? lights : chart
        Component {
            id: lights
            Aurora {
                quote: slot.snapshot
                now: stage.sceneTime
                motion: stage.animate
                centerQuoteTime: stage.centerQuoteTime
                staleText: stage.staleText
            }
        }
        Component {
            id: chart
            Chart {
                mode: slot.name
                city: stage.city
                quote: slot.snapshot
                now: stage.sceneTime
                motion: stage.animate
                centerQuoteTime: stage.centerQuoteTime
                staleText: stage.staleText
            }
        }
    }
    Slot { id: first }
    Slot { id: second }
    Text {
        objectName: "exchangeLabel"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: stage.exchangeBottomMargin
        z: 2
        text: stage.front.snapshot ? stage.front.snapshot.exchange : ""
        textFormat: Text.PlainText
        font.family: "Adwaita Sans"
        readonly property int labelSize: Math.max(10, Math.round(Math.min(stage.width,stage.height)*.012))
        font.pixelSize: labelSize
        font.letterSpacing: labelSize*.1
        color: stage.displayed === "Zen" ? "#eadaba" : "#dae6ed"
        opacity: .31
    }
    NumberAnimation {
        id: fade
        property var incoming
        target: stage
        property: "elapsed"
        from: 0; to: duration
        easing.type: stage.refocus ? Easing.Linear : Easing.InOutSine
        duration: stage.refocus ? 2000 : 820
        onFinished: stage.finish(incoming)
    }
    function finish(incoming) {
        front.active = false
        front.snapshot = null
        front = incoming
        front.layer.enabled = false
        front.z = 0
        if (mode !== displayed || quote !== front.snapshot) Qt.callLater(syncScene)
    }
    function syncScene() {
        if (!ready || suspended || changing || !quote) return
        if (displayed === mode && displayedSymbol === quote.symbol
                && front.snapshot.period === quote.period && front.snapshot.exchange === quote.exchange) {
            front.snapshot = quote
            return
        }
        // A provider failover keeps the original plain crossfade.
        refocus = displayed !== mode || displayedSymbol !== quote.symbol
            || front.snapshot?.period !== quote.period
        elapsed = 0
        const slot = front === first ? second : first
        slot.name = mode
        slot.snapshot = quote
        slot.z = 1
        slot.active = true
        if (animate && front.active) {
            slot.layer.enabled = true
            fade.incoming = slot
            fade.start()
        } else finish(slot)
    }
    Component.onCompleted: { sceneTime = now; ready = true; syncScene() }
    onNowChanged: if (!suspended) sceneTime = now
    onSuspendedChanged: {
        if (!ready || suspended) return
        // Apply only the latest data. Never replay hidden market movements.
        resuming = true
        sceneTime = now
        syncScene()
        Qt.callLater(() => resuming = false)
    }
    onModeChanged: syncScene()
    onQuoteChanged: syncScene()
    onAnimateChanged: if (!animate && changing) fade.complete()
}
