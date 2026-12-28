pragma ComponentBehavior: Bound
import QtQuick
import "Landscape.js" as Scenery
import "Seasons.js" as Seasons
import "Sky.js" as Sky

Item {
    id: scene
    required property var chart
    readonly property real u: chart.u
    readonly property real sx: width-chart.edge
    readonly property var terrain: width && height
        ? Scenery.terrain(width,height,u,sx,chart.plotTop+chart.depth) : null
    // Colour changes below a tenth of a percentage point are imperceptible
    // in the scenery. The price, ridge and beacon retain full precision.
    readonly property real weather: Math.round(chart.trend*10)/10
    // A five-second step moves the projected sun by less than a pixel at 4K.
    // Sample the supplied time exactly on first paint and on clock rollback.
    // Quotes, stale checks and the price animation keep the full host cadence.
    readonly property double now: chart.now
    property double skyTime: 0
    onNowChanged: {
        if (now < skyTime || now - skyTime >= 5000 || !skyTime)
            skyTime = now
    }
    readonly property var clock: Sky.position(chart.city ? skyTime : now,
        width/Math.max(1,height),chart.city)
    readonly property int localDay: Seasons.localDay(chart.now,chart.city)
    readonly property var season: Seasons.season(localDay,chart.city)
    readonly property var light: Scenery.lighting(clock,weather,season)
    readonly property real targetY: {
        const q=chart.quote
        return q ? chart.plotTop+chart.depth*q.points[q.points.length-1][1] : 0
    }
    readonly property real tipY: {
        const q=chart.old
        if (!chart.pairs || !q || chart.t>=1) return targetY
        const start=chart.plotTop+chart.depth*q.points[q.points.length-1][1]
        return start+(targetY-start)*chart.t
    }
    // The positions of the sun and the valley never invalidate the forest.
    readonly property string tintKey: [weather,clock.light,clock.day,clock.moonlight || 0,
        localDay,chart.city?.climate,chart.city?.lat].join("/")
    readonly property string skyKey: [tintKey,clock.moon ? [clock.x,clock.y,clock.moon.x,clock.moon.y,clock.moon.fraction] : clock.light ? clock.x : 0,Math.round(targetY/8)].join("/")
    function requestPaint() { ridge.requestPaint() }

    component Layer: Canvas {
        anchors.left: parent.left
        anchors.right: parent.right
        required property string cacheKey
        onCacheKeyChanged: requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        function context2d() {
            const c=getContext("2d")
            c.reset()
            c.translate(0,-y)
            return c
        }
    }
    Layer {
        objectName: "landscapeSky"
        height: scene.height
        cacheKey: scene.skyKey
        onPaint: if (scene.terrain)
            Scenery.background(context2d(),scene.chart,scene.terrain,scene.light,scene.targetY)
    }
    Layer {
        id: ridge
        objectName: "landscapeRidge"
        y: Math.floor(scene.chart.plotTop-scene.u*.04)
        height: Math.ceil(scene.height*.91)-y
        cacheKey: scene.tintKey + "/" + scene.light.dir.key
        onPaint: if (scene.chart.quote && width && height)
            Scenery.market(context2d(),scene.chart,scene.chart.samples(),scene.light,scene.terrain)
    }
    Layer {
        objectName: "landscapeForest"
        cacheKey: scene.tintKey
        y: Math.floor(scene.height*.5)
        height: scene.height-y
        onPaint: if (scene.terrain)
            Scenery.foreground(context2d(),scene.chart,scene.terrain,scene.light)
    }
    Canvas {
        // Move a small, cached texture. Only a trend reversal changes its paint.
        objectName: "landscapeBeacon"
        width: 100
        height: 224
        transformOrigin: Item.TopLeft
        opacity: 1-.12*scene.clock.light
        scale: scene.u/1080
        x: scene.sx-50*scale
        y: scene.tipY-170*scale
        readonly property color tint: scene.chart.beaconColors.line
        onTintChanged: requestPaint()
        onPaint: {
            const c=getContext("2d")
            c.reset()
            c.translate(50,170)
            Scenery.beacon(c,scene.chart.beaconColors)
        }
    }
}
