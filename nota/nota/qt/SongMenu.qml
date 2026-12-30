import QtQuick
import QtQuick.Controls.Basic

// меню правой кнопки; пункты решает browser.menuOf
Popup {
    id: menu
    property color accent
    property string fontName
    property string what
    property int row
    property var acts: []
    function openAt(item, m, w, r) {
        var p = item.mapToItem(parent, m.x, m.y)
        what = w; row = r
        acts = browser.menuOf(w, r)
        if (!acts.length) return
        x = Math.max(8, Math.min(p.x, parent.width - width - 8))
        y = Math.max(8, Math.min(p.y, parent.height - height - 8))
        open()
    }
    function showLists() {       // отдельно: смена пунктов уничтожает нажатую кнопку вместе с её кодом
        Qt.callLater(function () {
            acts = browser.ownLists()
            y = Math.max(8, Math.min(y, parent.height - height - 8))
        })
    }
    width: 246; height: Math.min(acts.length, 10) * 36 + 12       // плейлистов бывает много — листаются
    padding: 6
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 90 } }
    background: Rectangle { radius: 12 * player.roundWin; color: Qt.tint("#fa141418", Qt.alpha(menu.accent, 0.14)); border.color: "#28ffffff" }
    contentItem: ListView {
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: menu.acts.length > 10
            ScrollBar.vertical: ScrollBar { width: 6; policy: ScrollBar.AsNeeded }
            model: menu.acts
            delegate: Rectangle {
                id: mi
                required property var modelData
                width: 234; height: 36; radius: 8 * player.roundCard
                color: mim.containsMouse ? Qt.alpha(menu.accent, 0.4) : "transparent"
                Text { x: 14; width: parent.width - 24; elide: Text.ElideRight; textFormat: Text.PlainText; anchors.verticalCenter: parent.verticalCenter; text: mi.modelData[0]; color: "#ececf4"
                    font.family: menu.fontName; font.pixelSize: 14 }
                MouseArea { id: mim; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        var how = mi.modelData[1]
                        if (how === "lists") {       // тут же, вместо меню — плейлисты
                            menu.showLists()
                            return
                        }
                        menu.close()
                        browser.act(menu.what, menu.row, how)
                        if (how === "album" || how === "artist") player.setPage("library")
                    } }
            }
    }
}
