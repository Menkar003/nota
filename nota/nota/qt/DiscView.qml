import QtQuick
import QtQuick.Effects

// Диск вместо обложки (zen «обложка и волна», третий режим на R).
// Крутится, пока играет; на паузе тормозит и замирает. Новый альбом: старый диск укатывается влево,
// справа приезжает коробка, отъезжает — и под ней новый диск.
Item {
    id: view
    property bool on: false        // выбран диск
    property bool live: true       // zen на экране
    property color accent: "#8888a0"
    property real show: on ? 1 : 0           // 0 обложка .. 1 диск
    Behavior on show { NumberAnimation { duration: 450; easing.type: Easing.InOutCubic } }
    visible: show > 0

    property real angle: 0         // градусы
    property real speed: 0         // 0..1
    readonly property bool going: on && live && !player.paused && !change.running
    readonly property real fullSpeed: 48     // градусов в секунду: оборот за 7,5 с
    FrameAnimation {
        running: view.visible && view.live && (view.going || view.speed > 0)
        onTriggered: {
            var dt = Math.min(frameTime, 0.05), aim = view.going ? 1 : 0
            view.speed += (aim - view.speed) * (1 - Math.exp(-dt / (aim ? 0.9 : 0.7)))
            if (!aim && view.speed < 0.004) view.speed = 0
            view.angle = (view.angle + view.speed * view.fullSpeed * dt) % 360
        }
    }

    component Disc: ShaderEffect {
        property real shift: 0                   // сдвиг вбок, в поперечниках диска; катится, поэтому и поворачивается
        property real turned: 0
        property Image art: null
        readonly property real d: view.width     // поперечник
        width: d * pad; height: width
        x: (view.width - width) / 2 + shift * d
        y: (view.height - height) / 2
        fragmentShader: player.vinyl ? "shaders/vinyl.frag.qsb" : "shaders/disc.frag.qsb"
        property real angle: (turned + shift * 115) * Math.PI / 180     // путь в поперечник = 115°
        property real speed: view.speed
        property real px: 1 / Math.max(1, d * Screen.devicePixelRatio)
        property real pad: 1.18
        property real has: art && art.status === Image.Ready ? 1 : 0
        property real aspect: art && art.implicitHeight > 0 ? art.implicitWidth / art.implicitHeight : 1
        property color tint: view.accent
    }
    component Print: Image { visible: false; mipmap: true; smooth: true; sourceSize.width: 1600 }

    Print { id: artNew }
    Print { id: artOld }

    Item {
        anchors.fill: parent
        opacity: view.show
        scale: 0.9 + 0.1 * view.show
        Disc { id: oldDisc; art: artOld; visible: change.running && opacity > 0 }
        Disc { id: newDisc; art: artNew; turned: view.angle }
        Item {                      // коробка, из которой достали диск
            id: box
            property real shift: 0
            width: parent.width; height: parent.height
            x: shift * width
            visible: change.running && opacity > 0
            layer.enabled: visible
            layer.effect: MultiEffect { shadowEnabled: true; shadowBlur: 1.0; shadowOpacity: 0.7; shadowVerticalOffset: 12; shadowColor: "#000" }
            Rectangle { anchors.fill: parent; radius: 3; color: Qt.darker(view.accent, 2.2) }
            Image { anchors.fill: parent; source: artNew.source; fillMode: Image.PreserveAspectCrop; clip: true; mipmap: true; sourceSize.width: 1600 }
            Rectangle {             // корешок и кромка пластика; у конверта пластинки их нет
                visible: !player.vinyl
                anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                width: parent.width * 0.035; color: "#66000000"
                Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: "#40ffffff" }
            }
            Rectangle { anchors.fill: parent; radius: 3; color: "transparent"; border.width: 1; border.color: "#40ffffff" }
        }
    }

    readonly property real far: 1.25         // насколько уезжают в сторону
    SequentialAnimation {
        id: change
        ParallelAnimation {
            NumberAnimation { target: oldDisc; property: "shift"; from: 0; to: -view.far; duration: 700; easing.type: Easing.InCubic }
            SequentialAnimation {
                PauseAnimation { duration: 380 }
                NumberAnimation { target: oldDisc; property: "opacity"; from: 1; to: 0; duration: 320 }
            }
            SequentialAnimation {
                PauseAnimation { duration: 280 }
                ParallelAnimation {
                    NumberAnimation { target: box; property: "opacity"; from: 0; to: 1; duration: 350 }
                    NumberAnimation { target: box; property: "shift"; from: view.far; to: 0; duration: 720; easing.type: Easing.OutCubic }
                }
            }
        }
        PropertyAction { target: newDisc; property: "opacity"; value: 1 }
        PauseAnimation { duration: 140 }
        ParallelAnimation {
            NumberAnimation { target: box; property: "shift"; to: view.far; duration: 760; easing.type: Easing.InOutCubic }
            SequentialAnimation {
                PauseAnimation { duration: 440 }
                NumberAnimation { target: box; property: "opacity"; to: 0; duration: 320 }
            }
        }
        onStopped: { artOld.source = ""; newDisc.opacity = 1; oldDisc.opacity = 0; box.opacity = 0 }
    }

    Component.onCompleted: artNew.source = player.coverUrl
    Connections {
        target: player
        function onCoverChanged() {
            var u = player.coverUrl, was = artNew.source.toString()
            if (u === was) return                       // тот же альбом — тот же диск
            change.stop()
            if (view.on && view.live && was !== "" && u !== "") {
                artOld.source = was
                oldDisc.turned = view.angle
                oldDisc.shift = 0
                oldDisc.opacity = 1
                newDisc.opacity = 0
                box.opacity = 0
                artNew.source = u
                view.speed = 0
                view.angle = 0
                change.start()
            } else artNew.source = u
        }
    }
}
