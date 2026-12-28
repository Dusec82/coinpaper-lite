pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import QtQuick.Effects
import "Market.js" as Market

Item {
    id: view
    property var quote: null
    property bool centerQuoteTime: false
    property bool motion: true
    readonly property int ambientInterval: 96
    property double transitionStart: 0
    property real startTone: 0
    property real targetTone: 0
    property double now: Date.now()
    property string staleText: "STALE DATA"
    readonly property bool stale: !!current && Market.isStale(current.end, now)
    property var current: null
    property var previous: null
    property var pairs: null
    property real progress: 1
    property real tone: 0
    property real wave: 1
    property point waveCenter: Qt.point(0,0)
    property real phase: 0
    property bool started: false
    readonly property real aspect: width/Math.max(1,height)
    readonly property bool portrait: aspect < 1
    readonly property bool wide: aspect > 2.05
    readonly property real unit: Math.min(height, width * .96)
    readonly property real margin: width * (wide ? .073 : portrait ? .068 : .051)
    readonly property real plotWidth: width - margin*2
    readonly property real plotTop: height * (portrait ? .36 : .374)
    readonly property real depth: height * (portrait ? .36 : .387)
    readonly property real headerY: portrait ? height*.085 : height*.081
    readonly property real priceY: headerY + unit*(portrait ? .057 : .04)
    readonly property real changeY: priceY + unit*(portrait ? .147 : .116)
    readonly property real lineSize: Math.min(2.4, Math.max(1.25,unit*.00185))
    function mapPoint(x, y) {
        return Qt.point((margin+plotWidth*x)/Math.max(1,width),
                        (plotTop+depth*y)/Math.max(1,height))
    }
    readonly property string displayFont: "Adwaita Sans"
    readonly property string mono: "JetBrainsMono Nerd Font"
    readonly property color accent: tint("#ff6879", "#f0ca88", "#67f6ae")
    readonly property color ink: tint("#ffc3be", "#fff0ce", "#adffd0")
    // Qt can reuse cached shader programs without reporting Compiled on
    // the new items. Only an explicit error should expose the fallback.
    readonly property bool ready: !!current && sky.status !== ShaderEffect.Error
                                  && field.status !== ShaderEffect.Error
    opacity: ready ? 1 : 0

    function tint(down, neutral, up) {
        const f = Math.abs(tone)
        const a = Qt.color(neutral), b = Qt.color(tone > 0 ? up : down)
        return Qt.rgba(a.r+(b.r-a.r)*f, a.g+(b.g-a.g)*f, a.b+(b.b-a.b)*f, 1)
    }
    function accept() {
        if (!started || !quote || quote === current) return
        const old = current
        const next = quote
        const path = motion ? Market.tween(old, next) : null
        previous = old
        pairs = path
        progress = path ? 0 : 1
        current = next
        targetTone = Math.min(1,Math.max(-1,next.change / .55))
        startTone = tone
        transitionStart = Date.now()
        wave = 1
        if (path) {
            // The outgoing extreme leaving the sliding window is not a record.
            const high = next.high > old.high && next.points[next.hi][0] >= 1-(next.end-old.end)/next.span
            const low = next.low < old.low && next.points[next.lo][0] >= 1-(next.end-old.end)/next.span
            if (high || low) {
                const p = next.points[high ? next.hi : next.lo]
                waveCenter = Qt.point(p[0],p[1])
                wave = 0
            }
        } else {
            tone = targetTone
        }
    }
    onQuoteChanged: accept()
    Component.onCompleted: { started = true; accept() }
    function ease(ms, duration) {
        return ms >= duration ? 1 : 1 - Math.pow(1-ms/duration,3)
    }
    function advance(ms) {
        if (pairs) {
            progress = ease(ms,1550)
            if (progress === 1) pairs = null
        }
        if (wave < 1) wave = ease(ms,2700)
        if (tone !== targetTone)
            tone = ms >= 4400 ? targetTone : startTone+(targetTone-startTone)*ease(ms,4400)
    }
    onMotionChanged: if (!motion && started) advance(4400)

    // One clock for both the ambient shader and price transitions. Integrate
    // real elapsed time so a lower frame rate never slows the pulse or drift.
    Timer {
        id: clock
        property double lastTick
        readonly property bool moving: !!view.pairs || view.wave < 1 || view.tone !== view.targetTone
        interval: moving ? 32 : view.ambientInterval
        running: view.motion && view.visible
        repeat: true
        onRunningChanged: if (running) lastTick = Date.now()
        onTriggered: {
            const now = Date.now()
            view.phase = (view.phase + Math.max(0,Math.min(500,now-lastTick))*.0001) % (2*Math.PI)
            lastTick = now
            const elapsed = now-view.transitionStart
            if (moving) view.advance(elapsed < 0 ? 4400 : elapsed)
        }
    }

    ShaderEffect {
        id: field
        anchors.fill: parent
        fragmentShader: Qt.resolvedUrl("curtains.frag.qsb")
        onStatusChanged: if (status === ShaderEffect.Error) console.warn("Aurora field",log)
    }
    ShaderEffectSource {
        id: lightMap
        sourceItem: field
        hideSource: true
        visible: false
        smooth: true
        textureSize: Qt.size(Math.min(2560,Math.ceil(view.width*1.25)),
                             Math.min(1920,Math.ceil(view.height*1.25)))
    }
    ShaderEffect {
        id: sky
        anchors.fill: parent
        property variant silkMap: lightMap
        property real phase: view.phase
        property real scaleY: view.unit / Math.max(1,height)
        property real market: view.tone
        property real ratio: width / Math.max(1,height)
        property point endpoint: view.mapPoint(1,view.lastY)
        property point origin: view.mapPoint(view.waveCenter.x, view.waveCenter.y)
        property real wave: view.wave
        fragmentShader: Qt.resolvedUrl("aurora.frag.qsb")
        onStatusChanged: if (status === ShaderEffect.Error) console.warn("Aurora sky",log)
    }

    readonly property real lastY: {
        if (!current) return .5
        const pts = current.points, y = pts[pts.length-1][1]
        if (!pairs || !previous) return y
        const old = previous.points
        return y*progress + old[old.length-1][1]*(1-progress)
    }
    function path() {
        if (!current) return []
        const left = margin, w = plotWidth, h = depth, y = plotTop
        if (!pairs) return current.points.map(p => Qt.point(left+w*p[0],y+h*p[1]))
        const f = progress
        return pairs.map(p => Qt.point(left+w*(p[0]+(p[2]-p[0])*f), y+h*(p[1]+(p[3]-p[1])*f)))
    }
    readonly property var samples: path()
    readonly property var curve: Market.smooth(samples)
    readonly property real fadeY: plotTop + depth + height*.14
    readonly property real baselineY: curve.length ? curve[0].y : plotTop
    readonly property real fillRamp: width*.05
    readonly property real dpr: Math.max(0.01,Screen.devicePixelRatio)
    readonly property real leftOuter: Math.round(margin*dpr)/dpr
    readonly property real leftCut: Math.round((margin+fillRamp)*dpr)/dpr
    readonly property real rightCut: Math.round((width-margin-fillRamp)*dpr)/dpr
    readonly property real rightOuter: Math.round((width-margin)*dpr)/dpr
    readonly property var fillSlices: computeFillSlices()
    // Quantized only while the trend tone is animating; exact accent once settled.
    readonly property color edgeAccent: tone === targetTone ? accent
        : Qt.rgba(Math.round(accent.r*31)/31, Math.round(accent.g*31)/31, Math.round(accent.b*31)/31, accent.a)
    // One forward pass over the sorted curve for all three fill slices.
    function computeFillSlices() {
        const pts = curve, n = pts.length
        const a0 = leftOuter, a1 = leftCut, a2 = rightCut, a3 = rightOuter
        if (n < 2 || a0 >= a1 || a1 >= a2 || a2 >= a3) return {left: [], mid: [], right: []}
        let i = 0
        while (i < n && pts[i].x <= a0) i++
        const s0 = i
        while (i < n && pts[i].x < a1) i++
        const s1 = i
        while (i < n && pts[i].x <= a2) i++
        const s2 = i
        while (i < n && pts[i].x < a3) i++
        const s3 = i
        function yb(k, x) {
            if (k <= 0) return pts[0].y
            if (k >= n) return pts[n-1].y
            const a = pts[k-1], b = pts[k]
            return b.x - a.x > 1e-6 ? a.y + (b.y-a.y)*(x-a.x)/(b.x-a.x) : b.y
        }
        const L = [Qt.point(a0, yb(s0, a0))]
        for (let k = s0; k < s1; k++) if (pts[k].x > a0 && pts[k].x < a1) L.push(pts[k])
        L.push(Qt.point(a1, yb(s1, a1)))
        const M = [Qt.point(a1, yb(s1, a1))]
        for (let k = s1; k < s2; k++) if (pts[k].x > a1 && pts[k].x < a2) M.push(pts[k])
        M.push(Qt.point(a2, yb(s2, a2)))
        const R = [Qt.point(a2, yb(s2, a2))]
        for (let k = s2; k < s3; k++) if (pts[k].x > a2 && pts[k].x < a3) R.push(pts[k])
        R.push(Qt.point(a3, yb(s3, a3)))
        return {left: L, mid: M, right: R}
    }
    // Edge fade keeps full-height Canvas items (texture atlas behavior unchanged) but
    // clears and masks only the polygon's vertical band and skips full-surface reset.
    component EdgeFade: Canvas {
        required property bool leftEdge
        readonly property real startX: leftEdge ? view.leftOuter : view.rightCut
        readonly property real endX: leftEdge ? view.leftCut : view.rightOuter
        x: startX
        width: endX-startX
        height: view.height
        property var slice: leftEdge ? view.fillSlices.left : view.fillSlices.right
        property color accent: view.edgeAccent
        property real prevBandTop: 0
        property real prevBandBot: 0
        onSliceChanged: requestPaint()
        onAccentChanged: requestPaint()
        onXChanged: requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Component.onCompleted: requestPaint()
        onPaint: {
            const c = getContext("2d")
            const pts = slice
            if (pts.length < 2 || width <= 0 || height <= 0) return
            let minY = pts[0].y
            for (let i = 1; i < pts.length; i++) if (pts[i].y < minY) minY = pts[i].y
            const bandTop = Math.max(0, Math.min(height, Math.floor(minY) - 1))
            const bandBot = Math.max(0, Math.min(height, Math.ceil(view.fadeY) + 1))
            const clearTop = Math.min(bandTop, prevBandTop)
            const clearBot = Math.max(bandBot, prevBandBot)
            c.save()
            c.globalCompositeOperation = "source-over"
            c.globalAlpha = 1
            if (clearBot > clearTop) c.clearRect(0, clearTop, width, clearBot - clearTop)
            c.translate(-x, 0)
            c.beginPath()
            c.moveTo(pts[0].x, pts[0].y)
            for (let i=1; i<pts.length; i++) c.lineTo(pts[i].x, pts[i].y)
            c.lineTo(pts[pts.length-1].x, view.fadeY)
            c.lineTo(pts[0].x, view.fadeY)
            c.closePath()
            const g = c.createLinearGradient(0, view.plotTop, 0, view.fadeY)
            g.addColorStop(0, Qt.alpha(accent, .21))
            g.addColorStop(.52, Qt.alpha(accent, .103))
            g.addColorStop(1, Qt.alpha(accent, 0))
            c.fillStyle = g
            c.fill()
            c.globalCompositeOperation = "destination-in"
            const hg = c.createLinearGradient(leftEdge ? x : x+width, 0, leftEdge ? x+width : x, 0)
            hg.addColorStop(0, "rgba(0,0,0,0)")
            hg.addColorStop(1, "rgba(0,0,0,1)")
            c.fillStyle = hg
            c.fillRect(x, bandTop, width, Math.max(0, bandBot - bandTop))
            c.restore()
            prevBandTop = bandTop
            prevBandBot = bandBot
        }
    }
    Shape {
        id: area
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeWidth: -1
            fillGradient: LinearGradient {
                x1: 0; y1: view.plotTop
                x2: 0; y2: view.fadeY
                GradientStop { position: 0; color: Qt.alpha(view.accent,.21) }
                GradientStop { position: .52; color: Qt.alpha(view.accent,.103) }
                GradientStop { position: 1; color: Qt.alpha(view.accent,0) }
            }
            PathPolyline {
                path: {
                    const x0 = view.leftCut, x1 = view.rightCut
                    return view.fillSlices.mid.concat([Qt.point(x1, view.fadeY),
                                                      Qt.point(x0, view.fadeY)])
                }
            }
        }
        ShapePath {
            fillColor: "transparent"
            strokeColor: "#69e5efee"
            strokeWidth: Math.max(.9,view.unit*.0011)
            strokeStyle: ShapePath.DashLine
            dashPattern: [5,7]
            startX: view.margin; startY: view.baselineY
            PathLine { x: view.width-view.margin; y: view.baselineY }
        }
    }
    EdgeFade { leftEdge: true }
    EdgeFade { leftEdge: false }
    Shape {
        id: trace
        z: 1
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        layer.enabled: true
        layer.smooth: true
        ShapePath {
            fillColor: "transparent"
            strokeColor: view.ink
            strokeWidth: view.lineSize
            joinStyle: ShapePath.RoundJoin
            capStyle: ShapePath.RoundCap
            PathPolyline { path: view.curve }
        }
    }
    MultiEffect {
        anchors.fill: trace
        layer.enabled: true
        source: trace
        z: 0
        blurEnabled: true
        autoPaddingEnabled: false
        blur: .74
        blurMax: 16
        colorization: 1
        colorizationColor: view.accent
        brightness: .24
        opacity: .94
    }
    Shape {
        id: endHalo
        z: 1
        width: Math.max(32,view.unit*.064)
        height: width
        x: view.width-view.margin-width/2
        y: view.plotTop+view.depth*view.lastY-width/2
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: endHalo.width/2; centerY: endHalo.height/2
                centerRadius: endHalo.width/2
                focalX: centerX; focalY: centerY
                GradientStop { position: 0; color: Qt.alpha(view.ink,.34) }
                GradientStop { position: .45; color: Qt.alpha(view.accent,.16) }
                GradientStop { position: 1; color: Qt.alpha(view.accent,0) }
            }
            PathRectangle { width: endHalo.width; height: endHalo.height }
        }
    }
    Rectangle {
        z: 2
        width: Math.max(6,view.unit*.0105)
        height: width; radius: width/2
        x: view.width-view.margin-radius
        y: view.plotTop+view.depth*view.lastY-radius
        color: "#f6fff9"
    }

    component Label: Text {
        z: 2
        textFormat: Text.PlainText
        color: "#f6f7f4"
        font.family: view.displayFont
        font.hintingPreference: Font.PreferNoHinting
        font.features: ({ "tnum": 1 })
        renderType: Text.QtRendering
        style: Text.Outline
        styleColor: "#26000910"
    }
    component Marker: Item {
        id: marker
        required property bool high
        readonly property point pin: {
            const pts = view.samples
            if (!pts.length) return Qt.point(0,0)
            if (!view.pairs) return pts[high ? view.current.hi : view.current.lo]
            // Follow the visible extremum during scale changes and record updates.
            let best = pts[0]
            for (const p of pts)
                if (high ? p.y < best.y : p.y > best.y) best = p
            return best
        }
        readonly property real pinX: pin.x
        readonly property real pinY: pin.y
        readonly property var record: {
            const a = view.previous, b = view.current
            if (!b || !a || !view.pairs || view.plotWidth <= 0) return b
            const fx = (pinX-view.margin)/view.plotWidth
            const oldDistance = Math.abs(fx-a.points[high ? a.hi : a.lo][0])
            const newDistance = Math.abs(fx-b.points[high ? b.hi : b.lo][0])
            return oldDistance < newDistance ? a : b
        }
        readonly property real gap: Math.max(10, view.unit*.016)
        readonly property real size: Math.max(10,view.unit*(view.portrait ? .019 : .015))
        readonly property string stamp: record
            ? Market.extremeTime(record, high ? record.highAt : record.lowAt) : ""
        z: 3
        width: Math.max(meta.width,value.width)
        height: meta.height+value.height+view.unit*.001
        x: Math.max(view.margin*.55,Math.min(view.width-view.margin*.55-width,pinX-width/2))
        y: high ? pinY-gap-height : pinY+gap
        Rectangle {
            x: parent.pinX-parent.x-width/2
            y: parent.pinY-parent.y-height/2
            width: Math.max(4,view.unit*.0068)
            height: width
            radius: width/2
            color: view.ink
            visible: marker.pinX < view.width-view.margin-width
        }
        Shape {
            z: -1
            anchors.centerIn: parent
            width: parent.width*2.35
            height: width
            transform: Scale { origin.y: marker.width*1.175; yScale: .52 }
            ShapePath {
                strokeWidth: -1
                fillGradient: RadialGradient {
                    centerX: marker.width*1.175; centerY: marker.width*1.175
                    centerRadius: marker.width*1.15
                    focalX: centerX; focalY: centerY
                    GradientStop { position: 0; color: "#88031013" }
                    GradientStop { position: 1; color: "#00031013" }
                }
                PathRectangle { width: marker.width*2.35; height: marker.width*2.35 }
            }
        }
        Row {
            id: meta
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: parent.size*.57
            Label {
                text: marker.high ? "HIGH" : "LOW"
                font.family: view.mono
                font.pixelSize: marker.size
                font.weight: Font.DemiBold
                font.letterSpacing: marker.size*.1
                color: marker.high ? "#67f6ae" : "#ff6879"
            }
            Label {
                text: marker.stamp
                font.family: view.mono
                font.pixelSize: marker.size
                color: "#cedbdb"
            }
        }
        Label {
            id: value
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            text: marker.record ? "$" + Market.money(marker.high ? marker.record.high : marker.record.low,marker.record) : ""
            font.pixelSize: Math.max(13,view.unit*(view.portrait ? .027 : .021))
            font.weight: Font.DemiBold
            font.letterSpacing: view.unit*.0005
        }
    }
    Marker { high: true; objectName: "highMarker" }
    Marker { high: false; objectName: "lowMarker" }

    Label {
        x: view.margin; y: view.headerY
        text: view.current ? view.current.symbol + " / USD" : ""
        font.pixelSize: view.unit*(view.portrait ? .028 : .022)
        font.letterSpacing: view.unit*.0045
        font.weight: Font.Medium
    }
    Column {
        objectName: "quoteTimeBlock"
        x: view.centerQuoteTime ? (view.width - width)/2 : view.width - view.margin - width
        y: view.headerY
        spacing: view.unit*.005
        Label {
            anchors.right: parent.right
            font.family: view.mono
            font.pixelSize: Math.max(11,view.unit*(view.portrait ? .022 : .018))
            font.letterSpacing: view.unit*.001
            color: view.stale ? "#f8d098" : "#b2c2c6"
            text: {
                if (!view.current) return ""
                const d = new Date(view.current.end*1000)
                const time = Qt.formatDateTime(d,"HH:mm t")
                return view.stale ? Qt.formatDateTime(d,"dd.MM ") + time : time
            }
        }
        Row {
            anchors.right: parent.right
            spacing: warning.font.pixelSize*.55
            visible: view.stale
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: warning.font.pixelSize*.52
                height: width; radius: width/2
                color: warning.color
            }
            Label {
                id: warning
                objectName: "staleLabel"
                text: view.staleText
                color: "#ffbf73"
                font.family: view.mono
                font.weight: Font.DemiBold
                font.pixelSize: Math.max(10,view.unit*(view.portrait ? .018 : .014))
                font.letterSpacing: view.unit*.001
            }
        }
    }
    Row {
        id: price
        x: view.margin-view.unit*.004
        y: view.priceY
        readonly property string amount: view.current ? "$" + Market.money(view.current.price,view.current) : ""
        readonly property string prior: view.previous ? "$" + Market.money(view.previous.price,view.previous) : ""
        readonly property real slide: Math.min(1,view.progress*1.35)
        spacing: -view.unit*.0033
        Repeater {
            model: price.amount.length
            Item {
                id: digit
                required property int index
                readonly property string old: price.prior.charAt(index)
                readonly property string next: price.amount.charAt(index)
                readonly property real f: old === next ? 1 : price.slide
                readonly property real travel: view.unit*.014*(view.previous && view.current.price < view.previous.price ? -1 : 1)
                width: numeral.implicitWidth
                height: numeral.height
                component Figure: Label {
                    font.pixelSize: view.unit*Math.min(view.portrait ? .119 : .094,1.14/Math.max(1,price.amount.length))
                    font.weight: Font.DemiBold
                    style: Text.Normal
                }
                Figure {
                    text: digit.old
                    y: -digit.travel*digit.f
                    opacity: 1-digit.f
                }
                Figure {
                    id: numeral
                    text: digit.next
                    y: digit.travel*(1-digit.f)
                    opacity: digit.f
                }
            }
        }
    }
    Label {
        x: view.margin; y: view.changeY
        font.family: view.mono
        font.weight: Font.DemiBold
        font.pixelSize: view.unit*(view.portrait ? .027 : .023)
        font.letterSpacing: view.unit*.0007
        color: view.accent
        text: {
            if (!view.current) return ""
            const n = view.current.change
            return (n < 0 ? "−" : "+") + Math.abs(n).toFixed(2) + "%  ·  " + view.current.period
        }
    }
}
