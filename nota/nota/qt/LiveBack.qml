import QtQuick

// Живой фон нового вида: размытая обложка медленно плывёт, а навёл на плитку — тянется к её цветам.
Item {
    id: lb
    property Image was                       // прежняя и новая размытые обложки
    property Image now
    property real k: 0                       // 0 — прежняя, 1 — новая
    property real t: 0                       // время, секунды; идёт, пока играет
    property string tile: ""                 // картинка плитки под мышью
    property real dark: 1
    property real side: 0
    property bool onB: false
    property bool lit: false                 // картинка под мышью уже готова
    Behavior on side { NumberAnimation { duration: 450; easing.type: Easing.InOutSine } }
    Timer { id: rest; interval: 130; onTriggered: lb.aim() }      // мышь пролетает мимо — фон не дёргать
    onTileChanged: rest.restart()
    function aim() {
        if (tile === "") { lit = false; return }
        var cur = onB ? b : a, other = onB ? a : b
        if (cur.source.toString() === tile) { lit = cur.status === Image.Ready; return }
        if (hue.hover < 0.01) { cur.source = tile; lit = cur.status === Image.Ready }
        else { other.source = tile; if (other.status === Image.Ready) turn(other) }
    }
    function turn(im) { if (im.source.toString() !== tile) return; onB = im === b; side = onB ? 1 : 0; lit = true }
    component Tiny: Image { visible: false; asynchronous: true; smooth: true; sourceSize: Qt.size(16, 16); onStatusChanged: if (status === Image.Ready) lb.turn(this) }
    Tiny { id: a }
    Tiny { id: b }
    ShaderEffect {
        id: hue
        anchors.fill: parent
        blending: lb.opacity < 1
        fragmentShader: "shaders/live.frag.qsb"
        property var was: lb.was
        property var now: lb.now
        property var tileA: a
        property var tileB: b
        property real t: lb.t
        property real k: lb.k
        property real side: lb.side
        property real dark: lb.dark
        property real hover: lb.lit ? 0.92 : 0
        Behavior on hover { NumberAnimation { duration: 700; easing.type: Easing.InOutSine } }
    }
}
