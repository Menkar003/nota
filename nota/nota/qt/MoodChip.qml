import QtQuick

// кнопка-настроение: «Грусть», «Редкие треки»
Rectangle {
    id: mc
    property string label
    property bool on: false
    property color accent
    property string fontName
    property bool small: false
    signal clicked
    width: t.implicitWidth + (small ? 22 : 28); height: small ? 28 : 34; radius: height / 2 * player.roundBtn
    color: on ? accent : ma.containsMouse ? "#30ffffff" : "#16ffffff"
    Behavior on color { ColorAnimation { duration: 150 } }
    Text { id: t; anchors.centerIn: parent; text: mc.label; textFormat: Text.PlainText; color: mc.on ? (mc.accent.hslLightness < 0.42 ? "#ffffff" : "#0c0c12") : "#e0e0ee"
        font.family: mc.fontName; font.pixelSize: mc.small ? 12 : 13; font.weight: Font.DemiBold }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mc.clicked() }
}
