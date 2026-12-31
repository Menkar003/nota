import QtQuick
import QtQuick.Controls.Basic

// Очередь: что играет и что дальше. Клик — включить, ⠿ — перетащить, ✕ — убрать
Rectangle {
    id: qp
    property int topInset: 40
    property bool solid: false        // поверх текста или сетки — фон плотнее
    readonly property color accent: player.accent
    // надписи цвета обложки: в новом виде фон яркий, и сам цвет на нём терялся бы (красное на красном)
    readonly property color mark: player.fresh ? Qt.hsla(Math.max(0, accent.hslHue), accent.hslSaturation < 0.08 ? 0 : 0.95, 0.80, 1) : Qt.lighter(accent, 1.5)
    property var menu
    readonly property var now: browser.queueNow
    readonly property string fontName: player.face
    readonly property int rowH: 52
    signal gone                       // ушли на страницу исполнителя
    function openWho(what, row) { gone(); browser.act(what, row, "artist"); player.setPage("library") }
    // Закрытую очередь при смене песни не перестраивать (рывок), но спустя миг тихо подготовить — чтобы открывалась без заминки
    property bool warm: false
    onVisibleChanged: warm = true
    Timer { id: warmUp; interval: 1500; running: true; onTriggered: { list.grown = 0; qp.warm = true; grow.start() } }
    Timer { id: grow; interval: 24; repeat: true; onTriggered: { list.grown += qp.rowH; if (list.grown >= list.full) stop() } }     // по строке за кадр: все сразу — рывок
    Connections { target: browser.queueModel; function onModelAboutToBeReset() { if (!qp.visible) { qp.warm = false; warmUp.restart() } } }
    width: 360
    color: solid ? Qt.alpha(Qt.tint("#0c0c12", Qt.alpha(accent, 0.16)), 0.985) : Qt.rgba(0, 0, 0, 0.22)
    Rectangle { width: 1; height: parent.height; color: "#14ffffff" }
    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onWheel: function (w) { w.accepted = true } }

    component Pic: Item {
        id: pc
        property url source
        Rectangle { anchors.fill: parent; radius: 6 * player.roundCover; color: "#14ffffff" }
        Image { id: im; anchors.fill: parent; source: pc.source; visible: false; mipmap: true; asynchronous: true }
        ShaderEffect {
            anchors.fill: parent
            visible: im.status === Image.Ready
            fragmentShader: "shaders/corners.frag.qsb"
            property var source: im
            property real radius: 6 * player.roundCover
            property size res: Qt.size(width, height)
        }
    }

    Text { textFormat: Text.PlainText; id: ttl; x: 20; y: qp.topInset + 10; text: qsTr("Очередь"); color: "#ffffff"; font.family: qp.fontName; font.pixelSize: 22; font.weight: Font.Bold }

    Rectangle {     // играет сейчас
        id: nowBox
        x: 12; y: ttl.y + 42; width: parent.width - 24; height: 72; radius: 12 * player.roundCard
        color: player.fresh ? "#24ffffff" : Qt.alpha(qp.accent, 0.22)
        Pic { x: 10; anchors.verticalCenter: parent.verticalCenter; width: 52; height: 52; source: qp.now.thumb || "" }
        Column {
            x: 74; width: parent.width - 110; anchors.verticalCenter: parent.verticalCenter; spacing: 1
            Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: qp.now.title || ""; color: "#ffffff"; font.family: qp.fontName; font.pixelSize: 15; font.weight: Font.Bold }
            Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: qp.now.artist || ""; objectName: "queueNowWho"; color: nwm.containsMouse ? "#ffffff" : "#c4c4d2"; font.underline: nwm.containsMouse; font.family: qp.fontName; font.pixelSize: 13
                MouseArea { id: nwm; width: Math.min(parent.width, parent.implicitWidth); height: parent.height; enabled: parent.text !== ""
                    hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: qp.openWho("now", 0) } }
        }
        Text { textFormat: Text.PlainText; anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
            visible: !player.paused; text: "♪"; color: (player.fresh ? qp.mark : Qt.lighter(qp.accent, 1.5)); font.pixelSize: 16 }
        PauseMark { visible: player.paused; anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter; color: qp.mark }
    }

    ListView {
        id: list
        objectName: "queueList"
        x: 12; width: parent.width - 24
        anchors.top: nowBox.bottom; anchors.topMargin: 8
        readonly property real full: moodRow.y - y
        property real grown: 0
        height: qp.visible || !grow.running ? full : Math.min(full, grown)
        clip: true
        cacheBuffer: grow.running ? 0 : 320
        model: qp.visible || qp.warm ? browser.queueModel : null
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { width: 6; policy: ScrollBar.AsNeeded }
        property int from: -1          // что тащат
        property int to: -1            // перед каким местом положат
        property real mark: 0          // где черта, в координатах содержимого
        // список перечитывается после каждой правки — не прыгать наверх
        property real keepY: 0
        property string keepNow: ""
        Connections {
            target: browser.queueModel
            function onModelAboutToBeReset() { list.keepY = list.contentY - list.originY; list.keepNow = player.title }
            function onModelReset() {
                var y = list.keepNow === player.title ? list.keepY : 0
                list.forceLayout()
                list.contentY = list.originY + Math.max(0, Math.min(y, list.contentHeight - list.height))
            }
        }
        section.property: "part"
        section.delegate: Text { textFormat: Text.PlainText;
            required property string section
            width: ListView.view.width
            leftPadding: 8; topPadding: 12; bottomPadding: 6
            text: section
            elide: Text.ElideRight
            color: (player.fresh ? "#c4ffffff" : "#9a9ab0")
            font.family: qp.fontName; font.pixelSize: 12; font.weight: Font.DemiBold
        }
        delegate: Rectangle {
            id: row
            required property int index
            required property string title
            required property string artist
            required property string dur
            required property string thumb
            width: ListView.view.width; height: qp.rowH; radius: 8 * player.roundCard
            opacity: list.from === index ? 0.4 : 1
            color: rh.hovered || list.from === index ? "#1cffffff" : "transparent"
            HoverHandler { id: rh }
            MouseArea { id: rma; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; acceptedButtons: Qt.LeftButton | Qt.RightButton
                onClicked: function (m) { if (m.button === Qt.RightButton) qp.menu.openAt(rma, m, "queue", row.index); else player.queuePlay(row.index) } }
            Pic { x: rh.hovered ? 32 : 8; anchors.verticalCenter: parent.verticalCenter; width: 38; height: 38; source: row.thumb
                Behavior on x { NumberAnimation { duration: 110 } } }
            Column {
                x: rh.hovered ? 82 : 58; width: parent.width - x - 56; anchors.verticalCenter: parent.verticalCenter
                Behavior on x { NumberAnimation { duration: 110 } }
                Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: row.title; color: "#ececf4"; font.family: qp.fontName; font.pixelSize: 14 }
                Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: row.artist; objectName: "queueWho"; color: rwm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.underline: rwm.containsMouse; font.family: qp.fontName; font.pixelSize: 12
                MouseArea { id: rwm; width: Math.min(parent.width, parent.implicitWidth); height: parent.height; enabled: parent.text !== ""
                    hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: qp.openWho("queue", row.index) } }
            }
            Text { textFormat: Text.PlainText; visible: !rh.hovered; anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter
                text: row.dur; color: (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.pixelSize: 12 }
            Text { textFormat: Text.PlainText;
                visible: rh.hovered
                anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                text: "✕"; color: xm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#b0b0c4"); font.pixelSize: 15
                MouseArea { id: xm; anchors.fill: parent; anchors.margins: -10; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: player.queueRemove(row.index) }
            }
            Text { textFormat: Text.PlainText;
                visible: rh.hovered || grip.pressed
                x: 8; anchors.verticalCenter: parent.verticalCenter
                text: "⠿"; color: (player.fresh ? "#c4ffffff" : "#b0b0c4"); font.pixelSize: 17
                MouseArea {
                    id: grip
                    anchors.fill: parent; anchors.margins: -8
                    cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                    preventStealing: true
                    onPressed: { list.from = row.index; list.to = row.index }
                    onPositionChanged: function (m) {
                        var y = mapToItem(list, m.x, m.y).y
                        list.scrollDir = y < 24 ? -1 : y > list.height - 24 ? 1 : 0
                        list.aim(y)
                    }
                    onReleased: { var a = list.from, b = list.to; list.stopDrag(); player.queueMove(a, b) }
                    onCanceled: list.stopDrag()
                }
            }
        }
        property int scrollDir: 0
        property real lastY: 0
        function stopDrag() { from = -1; to = -1; scrollDir = 0 }
        function aim(y) {
            lastY = y
            y = Math.max(1, Math.min(height - 1, y)) + contentY
            var i = indexAt(20, y)
            if (i < 0) i = indexAt(20, y + 34)       // над заголовком части
            if (i < 0) { if (y > contentHeight + originY - 4) i = count - 1; else return }
            var it = itemAtIndex(i)
            if (!it) return
            var after = y > it.y + it.height / 2
            to = after ? i + 1 : i
            mark = after ? it.y + it.height : it.y
        }
        Timer {     // тащат к краю — список едет сам
            interval: 16; repeat: true; running: list.from >= 0 && list.scrollDir !== 0
            onTriggered: {
                var y = list.contentY + list.scrollDir * 7
                list.contentY = Math.max(list.originY, Math.min(y, list.originY + Math.max(0, list.contentHeight - list.height)))
                list.aim(list.lastY)
            }
        }
        Rectangle {     // сюда ляжет
            parent: list.contentItem
            visible: list.from >= 0 && list.to !== list.from && list.to !== list.from + 1
            y: list.mark - 1; x: 4; z: 5
            width: list.width - 8; height: 2; radius: 1 * player.round
            color: (player.fresh ? qp.mark : Qt.lighter(qp.accent, 1.5))
        }
    }
    Text { textFormat: Text.PlainText;
        visible: list.count === 0
        anchors.horizontalCenter: list.horizontalCenter
        y: list.y + 40
        horizontalAlignment: Text.AlignHCenter
        text: player.autoCan && player.autoplay ? qsTr("Подбираю похожие…") : qsTr("Дальше пусто.\nНаведи на песню и нажми значок справа.")
        color: (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.family: qp.fontName; font.pixelSize: 13
    }

    Item {      // какие похожие подбирать
        id: moodRow
        objectName: "moodRow"
        width: parent.width; anchors.bottom: autoRow.top
        visible: player.autoCan && player.autoplay && player.moods.length > 1
        height: visible ? 44 : 0
        Rectangle { width: parent.width; height: 1; color: "#14ffffff" }
        ListView {
            id: moodList
            anchors.fill: parent; anchors.topMargin: 8; anchors.bottomMargin: 8; leftMargin: 16; rightMargin: 16
            orientation: ListView.Horizontal; spacing: 6; clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: player.moods
            delegate: MoodChip { required property string modelData; required property int index; small: true; label: modelData; accent: qp.accent; fontName: qp.fontName
                on: player.mood === modelData || (player.mood === "" && index === 0); onClicked: player.setMood(index === 0 ? "" : modelData) }
            flickDeceleration: 700
            SideWheel { parent: moodList; anchors.fill: parent; z: 1; plain: true
                onMoved: function (d) { moodList.cancelFlick(); moodList.contentX = Math.max(-16, Math.min(Math.max(-16, moodList.contentWidth - moodList.width + 16), moodList.contentX - d)) } }
        }
    }

    Item {      // после альбома или песни — похожие, как в YT Music
        id: autoRow
        objectName: "autoRow"
        width: parent.width; height: player.autoCan ? 46 : 0; visible: height > 0
        anchors.bottom: parent.bottom; anchors.bottomMargin: list.count > 0 ? foot.height : 0
        Rectangle { width: parent.width; height: 1; color: "#14ffffff" }
        Text { textFormat: Text.PlainText; x: 20; anchors.verticalCenter: parent.verticalCenter; text: qsTr("Автовоспроизведение"); color: "#ececf4"; font.family: qp.fontName; font.pixelSize: 14 }
        Rectangle {
            anchors.right: parent.right; anchors.rightMargin: 20; anchors.verticalCenter: parent.verticalCenter
            width: 38; height: 22; radius: 11
            color: player.autoplay ? qp.accent : "#30ffffff"
            Behavior on color { ColorAnimation { duration: 150 } }
            Rectangle { y: 3; x: player.autoplay ? 19 : 3; width: 16; height: 16; radius: 8; color: player.autoplay && qp.accent.hslLightness > 0.7 ? "#101018" : "#ffffff"
                Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } } }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: player.toggleAutoplay() }
    }

    Item {
        id: foot
        width: parent.width; height: 48; anchors.bottom: parent.bottom
        visible: list.count > 0
        Rectangle { width: parent.width; height: 1; color: "#14ffffff" }
        Text { textFormat: Text.PlainText; x: 20; anchors.verticalCenter: parent.verticalCenter; text: browser.queueTotal; color: (player.fresh ? "#c4ffffff" : "#a0a0b4"); font.family: qp.fontName; font.pixelSize: 12; width: parent.width - 20 - 188; elide: Text.ElideRight }
        Text { textFormat: Text.PlainText;
            objectName: "saveQueueBtn"
            visible: browser.accountObj.state === "in" && player.autoCan
            anchors.right: clearT.left; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Сохранить")
            color: sv.containsMouse ? "#ffffff" : (player.fresh ? qp.mark : Qt.lighter(qp.accent, 1.5)); font.family: qp.fontName; font.pixelSize: 13; font.bold: true
            MouseArea { id: sv; anchors.fill: parent; anchors.margins: -8; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.saveQueue() }
        }
        Text { textFormat: Text.PlainText;
            id: clearT
            anchors.right: parent.right; anchors.rightMargin: 20; anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Очистить")
            color: cl.containsMouse ? "#ffffff" : (player.fresh ? qp.mark : Qt.lighter(qp.accent, 1.5)); font.family: qp.fontName; font.pixelSize: 13; font.bold: true
            MouseArea { id: cl; anchors.fill: parent; anchors.margins: -10; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: player.queueClear() }
        }
    }
}
