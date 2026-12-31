import QtQuick
import QtQuick.Controls.Basic

// список клавиш: кнопка «?» в шапке окна, клавиши ? и F1
Popup {
    id: box
    property color accent
    property string fontName
    readonly property var parts: [
        [qsTr("Везде"), [[qsTr("Пробел"), qsTr("пауза")], ["N  /  P", qsTr("следующая / прошлая")], ["+  /  −", qsTr("громкость")], ["Z", qsTr("открыть или закрыть zen")], ["E", qsTr("очередь")],
                   ["/", qsTr("поиск")], ["C", qsTr("альбом, который играет")], ["S", qsTr("перемешать")], ["F5", qsTr("обновить страницу")], ["Esc", qsTr("назад")], ["F11", qsTr("на весь экран")], [qsTr("Колёсико"), qsTr("нажать — листать мышью")], ["Q", qsTr("выйти")]].concat(browser.files ? [["O", qsTr("показать файл песни")]] : [])],
        [qsTr("В zen"), [["I", qsTr("следующий вид")], ["V", qsTr("другой эффект или волна")], ["Shift + V", qsTr("вернуть прошлый эффект")], ["Tab", qsTr("только визуализатор")], [qsTr("Щелчок по обложке"), qsTr("спрятать или достать пластинку")], ["R", qsTr("диск вместо обложки")],
                   ["F", qsTr("фон по жанру вкл / выкл")], ["←  /  →", qsTr("перемотка на 5 секунд")], ["Shift + ← / →", qsTr("перемотка на 30 секунд")], ["K", qsTr("подсветка: буквы или строка")],
                   ["[  /  ]", qsTr("сдвинуть слова раньше / позже")], ["T", qsTr("отметить строки самому")], ["Shift + T", qsTr("забыть свою отметку")]]],
        [qsTr("Тачпад, два пальца"), [[qsTr("Вправо"), qsTr("назад")], [qsTr("По полке"), qsTr("листать её вбок")], [qsTr("По волне песни"), qsTr("мотать песню")], [qsTr("Панель вверх"), qsTr("открыть zen, вниз — закрыть")],
                   [qsTr("Вбок в zen"), qsTr("следующая / прошлая")], [qsTr("Щипок"), qsTr("размер плиток")], [qsTr("Щипок в zen"), qsTr("на всё окно и обратно")]]]]
    anchors.centerIn: parent
    padding: 26
    modal: true
    focus: true
    background: Rectangle { radius: 12 * player.roundWin; color: "#161620"; border.color: "#30ffffff" }
    contentItem: Column {
        spacing: 16
        Text { textFormat: Text.PlainText; text: qsTr("Клавиши"); color: "#ffffff"; font.family: box.fontName; font.pixelSize: 20; font.bold: true }
        Grid {
            columns: box.parent && box.parent.width > 1230 ? 3 : 2
            spacing: 36
            Repeater {
                model: box.parts
                Column {
                    id: part
                    required property var modelData
                    spacing: 7
                    Text { textFormat: Text.PlainText; text: part.modelData[0]; color: Qt.lighter(box.accent, 1.4); font.family: box.fontName; font.pixelSize: 15; font.bold: true; bottomPadding: 4 }
                    Repeater {
                        model: part.modelData[1]
                        Row {
                            required property var modelData
                            spacing: 12
                            Text { textFormat: Text.PlainText; width: 118; text: modelData[0]; color: "#ffffff"; font.family: box.fontName; font.pixelSize: 14; font.weight: Font.DemiBold }
                            Text { textFormat: Text.PlainText; width: 230; text: modelData[1]; color: "#b4b4c6"; font.family: box.fontName; font.pixelSize: 14 }
                        }
                    }
                }
            }
        }
        Text { textFormat: Text.PlainText; text: qsTr("Работают и в русской раскладке. На песне, альбоме и нижней панели есть меню по правой кнопке мыши."); color: "#7a7a90"; font.family: box.fontName; font.pixelSize: 12 }
    }
}
