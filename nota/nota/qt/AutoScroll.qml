import QtQuick

// Нажал колёсико — страница едет за мышью, как в браузере: чем дальше от метки, тем быстрее. Кого листать, находит glide.py.
Item {
    id: auto
    property Item upDown: null        // что листаем вверх-вниз и вбок; нечего — null
    property Item sideways: null
    property point at                 // где нажали
    property point mouse
    readonly property bool on: upDown !== null || sideways !== null
    readonly property real dead: 14   // рядом с меткой стоим
    readonly property real vx: sideways ? speed(mouse.x - at.x) : 0
    readonly property real vy: upDown ? speed(mouse.y - at.y) : 0
    function speed(d) { return Math.abs(d) < dead ? 0 : (d > 0 ? 1 : -1) * Math.min(9000, 2.2 * Math.pow(Math.abs(d) - dead, 1.35)) }

    FrameAnimation {
        running: auto.on
        onTriggered: {
            var dt = Math.min(frameTime, 0.05), f = auto.upDown, s = auto.sideways
            if (f && auto.vy !== 0) {
                var top = f.originY - f.topMargin
                f.contentY = Math.max(top, Math.min(f.contentY + auto.vy * dt, Math.max(top, f.originY + f.contentHeight + f.bottomMargin - f.height)))
            }
            if (s && auto.vx !== 0) {
                var left = s.originX - s.leftMargin
                s.contentX = Math.max(left, Math.min(s.contentX + auto.vx * dt, Math.max(left, s.originX + s.contentWidth + s.rightMargin - s.width)))
            }
        }
    }

    Rectangle {
        id: mark
        x: auto.at.x - width / 2; y: auto.at.y - height / 2
        width: 36; height: 36; radius: 18
        color: "#e0181820"
        border.color: "#50ffffff"
        opacity: auto.on ? 1 : 0
        scale: auto.on ? 1 : 0.6
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 140 } }
        Behavior on scale { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        Rectangle { anchors.centerIn: parent; width: 5; height: 5; radius: 2.5; color: "#ffffff" }
        property bool tall: true
        property bool wide: false
        Connections { target: auto; function onOnChanged() { if (auto.on) { mark.tall = auto.upDown !== null; mark.wide = auto.sideways !== null } } }      // пока гаснет — стрелки прежние
        Repeater {
            model: 4        // стрелки: вверх, вправо, вниз, влево
            Item {
                id: arrow
                required property int index
                anchors.fill: parent
                rotation: index * 90
                visible: index % 2 ? mark.wide : mark.tall
                readonly property real v: index % 2 ? auto.vx : auto.vy
                opacity: (index === 0 || index === 3 ? v < 0 : v > 0) ? 1 : 0.45
                Rectangle { x: 13; y: 8; width: 6; height: 2; rotation: -45; antialiasing: true; color: "#ffffff" }
                Rectangle { x: 17; y: 8; width: 6; height: 2; rotation: 45; antialiasing: true; color: "#ffffff" }
            }
        }
    }
}
