import QtQuick

// Обложка со скруглёнными углами. Без layer: в сетке их десятки, и на каждую шёл бы свой слой в видеопамяти.
Item {
    id: art
    property alias source: im.source
    property alias status: im.status
    property real radius
    Image { id: im; anchors.fill: parent; asynchronous: true; smooth: true; mipmap: true; visible: false }
    ShaderEffect {
        anchors.fill: parent
        opacity: im.status === Image.Ready ? 1 : 0
        visible: opacity > 0 && im.status === Image.Ready
        Behavior on opacity { NumberAnimation { duration: 200 } }
        fragmentShader: "shaders/cover.frag.qsb"
        property var source: im
        property real radius: art.radius
        property size res: Qt.size(width, height)
        readonly property real k: im.implicitHeight > 0 && height > 0 ? (im.implicitWidth / im.implicitHeight) / (width / height) : 1
        property size crop: k > 1 ? Qt.size(1 / k, 1) : Qt.size(1, k)
    }
}
