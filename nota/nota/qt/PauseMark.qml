import QtQuick

// «Пауза» двумя палочками. НЕ буквами: такого знака в обычных шрифтах нет, и система ищет его по всем установленным —
// когда их тысячи, окно стоит 80–200 мс на первой же паузе (30.12)
Item {
    id: pm
    property color color: "#ffffff"
    width: 9; height: 10
    Repeater { model: 2
        Rectangle { required property int index; x: index * 6; width: 3; height: pm.height; radius: 1; color: pm.color } }
}
