import QtQuick
import QtQuick.Window

// То, что лежит в конверте: пластинка или CD с обложкой. Крутит его тот, кто поставил (turned, градусы).
Item {
    id: pl
    property url source
    property real turned: 0
    property color accent: "#8888a0"
    property int pixels: 640                 // какой крупности брать картинку
    readonly property bool ready: im.status === Image.Ready
    Image { id: im; source: pl.source; visible: false; asynchronous: true; mipmap: true; smooth: true; sourceSize.width: pl.pixels; retainWhileLoading: true }
    ShaderEffect {
        anchors.centerIn: parent
        width: parent.width * pad; height: width
        fragmentShader: player.vinyl ? "shaders/vinyl.frag.qsb" : "shaders/disc.frag.qsb"
        property Image art: im
        property real angle: pl.turned * Math.PI / 180
        property real speed: 1
        property real px: 1 / Math.max(1, pl.width * Screen.devicePixelRatio)
        property real pad: 1.18
        property real has: pl.ready ? 1 : 0
        property real aspect: im.implicitHeight > 0 ? im.implicitWidth / im.implicitHeight : 1
        property color tint: pl.accent
    }
}
