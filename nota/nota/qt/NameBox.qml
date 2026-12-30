import QtQuick
import QtQuick.Controls.Basic

// спросить имя нового плейлиста
Popup {
    id: box
    property color accent
    property string fontName
    property string heading
    anchors.centerIn: parent
    width: 400; padding: 22
    modal: true; focus: true
    background: Rectangle { radius: 12 * player.roundWin; color: Qt.tint("#141418", Qt.alpha(box.accent, 0.12)); border.color: "#30ffffff" }
    function ask(h) { heading = h; name.text = ""; open(); name.forceActiveFocus() }
    function done() { if (name.text.trim() === "") return; browser.makeList(name.text); close() }
    contentItem: Column {
        spacing: 14
        Text { textFormat: Text.PlainText; text: box.heading; color: "#ffffff"; font.family: box.fontName; font.pixelSize: 20; font.bold: true }
        TextField {
            id: name
            objectName: "listName"
            width: parent.width; height: 40; leftPadding: 12; maximumLength: 140
            placeholderText: qsTr("Как назвать?"); placeholderTextColor: "#8a8aa0"; color: "#ececf4"
            font.family: box.fontName; font.pixelSize: 15
            background: Rectangle { radius: 10 * player.roundCard; color: "#18ffffff"; border.color: name.activeFocus ? box.accent : "#20ffffff" }
            Keys.onReturnPressed: box.done()
            Keys.onEnterPressed: box.done()
        }
        Text { textFormat: Text.PlainText; text: qsTr("Появится в твоём YouTube Music, видеть его будешь только ты."); width: parent.width; wrapMode: Text.Wrap; color: "#9a9aac"; font.family: box.fontName; font.pixelSize: 12 }
        Row {
            anchors.right: parent.right
            spacing: 10
            MoodChip { label: qsTr("Отмена"); accent: box.accent; fontName: box.fontName; onClicked: box.close() }
            MoodChip { objectName: "listOk"; label: qsTr("Создать"); on: true; opacity: name.text.trim() === "" ? 0.5 : 1; accent: box.accent; fontName: box.fontName; onClicked: box.done() }
        }
    }
}
