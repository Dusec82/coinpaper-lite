import QtQuick

QtObject {
    required property var channel
    readonly property var current: channel ? channel.selectedQuote : null
    readonly property bool waiting: !!channel && channel.polling && !channel.failed
    property var shown: null

    // The old feed can unsubscribe before the new channel binding settles.
    // Never unmap the wallpaper for an intermediate null, even on a cache hit.
    function sync() {
        if (current || !waiting) shown = current
    }
    onCurrentChanged: Qt.callLater(sync)
    onWaitingChanged: Qt.callLater(sync)
    Component.onCompleted: sync()
}
