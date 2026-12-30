import QtQuick

// Листание вбок: тачпад вправо-влево, наклон колёсика, Shift + колёсико. Движение вверх-вниз отдаёт странице под собой.
// Клики и наведение не трогает: кладётся поверх ряда.
MouseArea {
    id: side
    property bool plain: false       // обычное колёсико мыши тоже листает вбок (узкий ряд кнопок)
    property int axis: 0             // куда поехали пальцы, туда и весь жест: 1 — вбок, 2 — вверх-вниз
    property real last: 0
    signal moved(real d)
    acceptedButtons: Qt.NoButton
    onWheel: function (w) {
        var fine = w.pixelDelta.x !== 0 || w.pixelDelta.y !== 0
        var x = fine ? w.pixelDelta.x : w.angleDelta.x, y = fine ? w.pixelDelta.y : w.angleDelta.y, now = Date.now()
        if (x === 0 && y === 0) { w.accepted = false; return }
        if (now - last > 150) axis = 0
        last = now
        if (axis === 0) axis = Math.abs(x) > Math.abs(y) ? 1 : 2
        if (axis === 1) side.moved(x)
        else if (!fine && (side.plain || w.modifiers & Qt.ShiftModifier)) side.moved(y)
        else w.accepted = false
    }
}
