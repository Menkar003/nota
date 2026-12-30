import QtQuick
import QtQuick.Window

// Взмах двумя пальцами по тачпаду: за один жест — одно действие. Клики и наведение не трогает.
// Пока пальцы едут вбок, окно показывает стрелку у края (win.pull).
MouseArea {
    id: sw
    property bool sides: true        // ловить вбок
    property bool updown: false      // ловить вверх-вниз
    property real far: 170           // столько точек — это уже взмах, а не дрожь
    property int axis: 0
    property real sum: 0
    property real last: 0
    property bool done: false
    signal goRight
    signal goLeft
    signal goUp
    signal goDown
    acceptedButtons: Qt.NoButton
    function show(v) { if (Window.window && Window.window.pull !== undefined) Window.window.pull = v }
    Timer { id: rest; interval: 180; onTriggered: sw.show(0) }
    onWheel: function (w) {
        var x = w.pixelDelta.x, y = w.pixelDelta.y, now = Date.now()
        if (x === 0 && y === 0) {        // пальцы положили или убрали: следующий взмах — новый (колёсико мыши — вообще не взмах)
            last = 0
            if (Window.window && Window.window.swiped !== undefined) Window.window.swiped = false
            w.accepted = false
            return
        }
        if (now - last > 150) { axis = 0; sum = 0; done = false }
        last = now
        if (axis === 0) axis = Math.abs(x) > Math.abs(y) ? 1 : 2
        if (!(axis === 1 ? sides : updown)) { w.accepted = false; return }
        if (Window.window && Window.window.swiped !== undefined) Window.window.swiped = true      // докатывать взмах нечего (glide.py)
        if (done) return
        sum += axis === 1 ? x : y
        if (axis === 1) { show(Math.max(-1, Math.min(1, sum / far))); rest.restart() }
        if (Math.abs(sum) < far) return
        done = true
        if (axis === 1) { if (sum > 0) goRight(); else goLeft() }
        else if (sum > 0) goDown(); else goUp()
    }
}
