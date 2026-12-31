import QtQuick
import QtQuick.Shapes
import QtQuick.Controls.Basic
import QtQuick.Effects

// Библиотека: слева поиск и исполнители, справа сетка альбомов / альбом / найденное
Item {
    id: lib
    property int barH: 110
    // щипок по тачпаду — плитки крупнее или мельче, как в «Фото»
    PinchHandler {
        target: null
        property real from: 210
        onActiveChanged: if (active) from = player.look.tile
        onActiveScaleChanged: {
            var t = Math.round(from * activeScale / 15) * 15
            if (active && Math.abs(t - player.look.tile) >= 15) player.setLooks({ tile: Math.max(140, Math.min(380, t)) })
        }
    }
    property real wholeW: width     // ширина окна вместе с очередью
    property real inset: 0         // сколько справа занято очередью (едет вместе с ней)
    property real queueW: 0        // сколько займёт открытая очередь; 0 — она ложится поверх
    property int insetTarget: 0    // сколько будет занято
    property int topInset: 0       // место под шапку окна
    // новый вид (player.fresh): поворот пластинки, сочный цвет обложки, картинка плитки под мышью — для фона
    // надписи цвета обложки: в новом виде фон яркий, и сам цвет на нём терялся бы (красное на красном)
    readonly property color mark: player.fresh ? Qt.hsla(Math.max(0, accent.hslHue), accent.hslSaturation < 0.08 ? 0 : 0.95, 0.80, 1) : Qt.lighter(accent, 1.5)
    readonly property bool discSeen: headDisc.visible
    property real spin: 0
    property color hot: accent
    property color hotInk: "#0c0c12"
    property string hoverPic: ""
    property Item hoverTile: null
    function tint(tile, pic) { if (pic !== "") { hoverTile = tile; hoverPic = pic } else if (hoverTile === tile) { hoverTile = null; hoverPic = "" } }
    // Ширина, под которую обрезаются надписи: пока очередь едет, она не меняется (сразу «с очередью»).
    // Обрезать все строки заново на каждом кадре нельзя: рывки.
    readonly property real calmW: wholeW - (inset > 0 ? queueW : 0)
    readonly property real slack: inset > 0 ? queueW - inset : 0       // сколько ещё ехать до calmW
    // Невидимые страницы ширину не меняют вовсе (keptW), а раскладываются, когда их откроют. Раньше они догоняли по таймеру через 350 мс
    // после очереди — все полки разом, 90–160 мс, и следующее нажатие попадало в эту заминку.
    readonly property color accent: player.accent
    property var menu                   // меню правой кнопки, общее на всё окно (SongMenu в Main)
    readonly property string fontName: player.face
    property alias searchField: search
    signal keyPressed(var e)
    property int hoverRow: -1      // песня под мышкой (клавиша O — показать её файл)

    function focusContent() {
        if (lookBox.shown) { lookBox.forceActiveFocus(); return }
        if (browser.view === "home") home.forceActiveFocus()
        else if (browser.view === "artist") artistView.forceActiveFocus()
        else if (browser.view === "grid") grid.forceActiveFocus()
        else tracks.forceActiveFocus()
    }

    // ---------- анимация смены вида (сетка ↔ альбом, смена исполнителя, поиск) ----------
    property real fade: 1          // проявление содержимого
    property real slide: 0         // сдвиг снизу
    property bool justOpened: false   // только что открыли — плитки/строки появляются «лесенкой»
    Timer { id: introTimer; interval: 700; onTriggered: lib.justOpened = false }
    ParallelAnimation {
        id: viewIntro
        NumberAnimation { target: lib; property: "fade"; from: 0; to: 1; duration: 260; easing.type: Easing.OutCubic }
        NumberAnimation { target: lib; property: "slide"; from: 22; to: 0; duration: 340; easing.type: Easing.OutCubic }
    }
    function intro() { justOpened = true; introTimer.restart(); viewIntro.restart() }
    Connections { target: browser; function onViewChanged() { if (!browser.quiet) lib.intro() } }
    Connections { target: browser.gridModel; function onModelReset() { lib.intro() } }
    Connections { target: browser.tracksModel; function onModelReset() { if (!browser.quiet) lib.intro() } }

    // ---------- слева ----------
    Rectangle {
        id: side
        width: 270
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.bottomMargin: lib.barH
        color: Qt.rgba(0, 0, 0, player.look.side)

        Text { textFormat: Text.PlainText; visible: player.fresh && lib.topInset > 0; x: 20; y: 7; text: "нота"
            color: "#ffffff"; font.family: lib.fontName; font.pixelSize: 21; font.weight: Font.Bold }

        TextField {
            id: search
            x: 16; y: lib.topInset > 0 ? lib.topInset + 4 : 16
            width: parent.width - 32
            height: 38
            placeholderText: qsTr("Поиск  ( / )")
            // цвет от обложки, меняется плавно вместе с фоном
            property color tone: lib.accent
            Behavior on tone { ColorAnimation { duration: 700 } }
            placeholderTextColor: Qt.tint((player.fresh ? "#c4ffffff" : "#9a9aa6"), Qt.alpha(tone, 0.3))
            color: "#e8e8f0"
            selectionColor: tone
            font.family: lib.fontName
            font.pixelSize: 15
            leftPadding: 12
            background: Rectangle {
                radius: 10 * player.roundCard
                color: Qt.alpha(Qt.tint("#121216", Qt.alpha(search.tone, search.activeFocus ? 0.38 : 0.24)), 0.8)
                border.color: search.activeFocus ? Qt.lighter(search.tone, 1.2) : Qt.alpha(search.tone, 0.45)
                border.width: 1
            }
            onTextChanged: if (browser.openLink(text)) { text = ""; searchTimer.stop() } else { searchTimer.restart(); if (activeFocus) asked.wake() }      // вставили ссылку — открыть
            Timer { id: searchTimer; interval: 180; onTriggered: browser.search(search.text) }
            Keys.onEscapePressed: { search.text = ""; lib.focusContent() }
            Keys.onReturnPressed: if (asked.shown && asked.cur >= 0) asked.pick(asked.cur); else lib.focusContent()
            Keys.onEnterPressed: if (asked.shown && asked.cur >= 0) asked.pick(asked.cur); else lib.focusContent()
            Keys.onDownPressed: if (asked.shown && search.text === "") asked.cur = Math.min(asked.cur + 1, asked.count - 1); else lib.focusContent()
            Keys.onUpPressed: if (asked.shown) asked.cur = Math.max(asked.cur - 1, -1)
            onPressed: asked.wake()
            onActiveFocusChanged: if (activeFocus) asked.wake(); else { asked.want = false; if (text.trim() !== "") browser.keepSearch(text) }
        }

        NumberAnimation { id: turnIn; targets: [nav, lists, artists]; property: "opacity"; from: 0; to: 1; duration: 320; easing.type: Easing.OutCubic }   // «Что в ноте» сменили: вкладки проявляются
        Connections { target: browser; function onFilesChanged() { if (browser.query === "") search.text = "" } function onTabsTurned() { turnIn.restart() } }
        Column {     // главная и библиотека
            id: nav
            objectName: "nav"
            height: implicitHeight
            Behavior on height { enabled: turnIn.running; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
            anchors.top: search.bottom
            anchors.topMargin: 12
            width: parent.width
            Repeater {
                readonly property bool inside: browser.accountObj.state === "in"
                readonly property var own: [[qsTr("Моя музыка"), "grid"]]
                readonly property var tube: [["YouTube Music", "home"]]
                readonly property var mine: [[qsTr("Часто слушаю"), "mine"]]
                model: browser.files ? (player.music === "both" ? tube.concat(own) : own.concat(tube)).concat(inside ? [[qsTr("Библиотека"), "library"], [qsTr("История"), "history"]] : []).concat(mine)
                     : (inside ? [[qsTr("Главная"), "home"], [qsTr("Библиотека"), "library"], [qsTr("История"), "history"]] : [[qsTr("Главная"), "home"], [qsTr("История"), "grid"]]).concat(mine)
                Rectangle {
                    id: nrow
                    required property var modelData
                    readonly property bool own: browser.pageId === "library" || browser.pageId === "history" || browser.pageId === "mine"
                    readonly property bool sel: browser.files && modelData[1] === "home" ? browser.yt && !own : browser.files && modelData[1] === "grid" ? !browser.yt
                        : modelData[1] === "home" || modelData[1] === "grid" ? browser.view === modelData[1] : browser.pageId === modelData[1]
                    readonly property bool soft: player.fresh       // новый вид: значок и скруглённая подложка
                    x: soft ? 10 : 0; width: nav.width - x * 2; height: 40; radius: soft ? 10 * player.roundCard : 0
                    color: sel ? soft ? "#26ffffff" : Qt.alpha(lib.accent, 0.22) : nm.containsMouse ? "#12ffffff" : "transparent"
                    Rectangle { width: 3; height: parent.height; color: lib.accent; visible: nrow.sel && !nrow.soft }
                    Loader { active: nrow.soft; x: 12; anchors.verticalCenter: parent.verticalCenter; sourceComponent: QIcon { color: nrow.sel ? lib.hot : "#c8c8d8"
                        kind: ({ home: browser.files ? "tube" : "home", grid: browser.files ? "disc" : "clock", library: "shelf", history: "clock", mine: "heart" })[nrow.modelData[1]] || "disc" } }
                    Text { textFormat: Text.PlainText; x: nrow.soft ? 42 : 18; anchors.verticalCenter: parent.verticalCenter; text: nrow.modelData[0]
                        color: nrow.sel ? "#ffffff" : "#c8c8d8"; font.family: lib.fontName; font.pixelSize: 15; font.bold: true }
                    MouseArea { id: nm; anchors.fill: parent; hoverEnabled: true
                        onClicked: { var go = lib.focusContent; search.text = ""; var k = nrow.modelData[1]; if (k === "home") browser.goHome(); else if (k === "library") browser.openLibrary(); else if (k === "history") browser.openHistory(); else if (k === "mine") browser.openMine(); else browser.selectArtist(0); go() } }
                }
            }
            Item { width: 1; height: 10 }
            Rectangle { x: 18; width: parent.width - 36; height: 1; color: "#1cffffff" }
        }
        ListView {   // плейлисты аккаунта; в «Моей музыке» на их месте исполнители
            id: lists
            objectName: "lists"
            visible: browser.accountObj.state === "in" && (browser.files ? browser.yt : browser.view !== "grid")
            anchors.top: nav.bottom
            anchors.topMargin: 10
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: updRow.visible ? updRow.top : accRow.top
            clip: true
            model: browser.listsModel
            header: Item {        // новый плейлист
                width: ListView.view.width; height: 38
                Text { textFormat: Text.PlainText; x: 18; anchors.verticalCenter: parent.verticalCenter; text: qsTr("Плейлисты"); color: (player.fresh ? "#a4ffffff" : "#7a7a90"); font.family: lib.fontName; font.pixelSize: 13; font.weight: Font.DemiBold }
                Rectangle {
                    objectName: "newListBtn"
                    anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                    width: 26; height: 26; radius: 13 * player.roundBtn; color: nlm.containsMouse ? Qt.alpha(lib.accent, 0.45) : "#16ffffff"
                    Rectangle { anchors.centerIn: parent; width: 11; height: 2; radius: 1; color: "#e8e8f2" }
                    Rectangle { anchors.centerIn: parent; width: 2; height: 11; radius: 1; color: "#e8e8f2" }
                    MouseArea { id: nlm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.newList() }
                }
            }
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { width: 6; policy: ScrollBar.AsNeeded }
            delegate: Rectangle {
                id: lrow
                required property int index
                required property string title
                required property string sub
                required property string id
                width: ListView.view.width
                height: sub !== "" ? 50 : 38
                readonly property bool sel: browser.pageId === id
                color: sel ? (player.fresh ? "#26ffffff" : Qt.alpha(lib.accent, 0.22)) : lm.containsMouse ? "#12ffffff" : "transparent"
                Rectangle { width: 3; height: parent.height; color: lib.accent; visible: lrow.sel }
                Column {
                    x: 18; width: parent.width - 34
                    anchors.verticalCenter: parent.verticalCenter
                    Text { width: parent.width; elide: Text.ElideRight; text: lrow.title; textFormat: Text.PlainText
                        color: lrow.sel ? "#ffffff" : "#c8c8d8"; font.family: lib.fontName; font.pixelSize: 14; font.bold: lrow.index === 0 }
                    Text { width: parent.width; elide: Text.ElideRight; visible: lrow.sub !== ""; text: lrow.sub; textFormat: Text.PlainText
                        color: (player.fresh ? "#a4ffffff" : "#7a7a90"); font.family: lib.fontName; font.pixelSize: 12 }
                }
                MouseArea { id: lm; anchors.fill: parent; hoverEnabled: true
                    onClicked: { var go = lib.focusContent; search.text = ""; browser.openList(lrow.index); go() } }
            }
        }
        Rectangle {  // вышло обновление
            id: updRow
            objectName: "updRow"
            readonly property string st: browser.updObj.state      // не заводить в файле id: st — он перекроет, и плашка висит всегда (сборка 8)
            visible: st !== ""
            anchors.bottom: accRow.top; anchors.bottomMargin: 8
            x: 12; width: parent.width - 24; height: 52; radius: 10 * player.roundCard
            color: st === "ready" ? (um.containsMouse ? Qt.lighter(lib.accent, 1.15) : lib.accent) : um.containsMouse ? "#ff3a3a4c" : "#ff2a2a38"
            readonly property color ink: st === "ready" && lib.accent.hslLightness > 0.45 ? "#0c0c12" : "#ffffff"
            Column {
                anchors.verticalCenter: parent.verticalCenter; x: 14; width: parent.width - 24
                Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: parent.parent.st === "ready" ? qsTr("Вышло обновление") : (browser.updObj.fromInstaller ? qsTr("Нужно обновить ноту") : qsTr("Пора обновить систему")); color: parent.parent.ink; font.family: lib.fontName; font.pixelSize: 14; font.bold: true }
                Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: parent.parent.st === "ready" ? qsTr("Нажми, чтобы перезапустить") : qsTr("Иначе песни могут не играть"); color: parent.parent.ink; opacity: 0.8; font.family: lib.fontName; font.pixelSize: 12 }
            }
            MouseArea { id: um; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.updObj.click() }
        }
        Rectangle {  // аккаунт
            id: accRow
            objectName: "accRow"
            readonly property var acc: browser.accountObj
            anchors.bottom: reportBtn.top
            x: 12; width: parent.width - 24; height: 42; radius: 10 * player.roundCard
            color: am2.containsMouse ? Qt.alpha(lib.accent, 0.30) : Qt.alpha(lib.accent, 0.16)
            Rectangle {
                id: ava
                visible: accRow.acc.state === "in"
                x: 8; anchors.verticalCenter: parent.verticalCenter
                width: 28; height: 28; radius: 14 * player.roundBtn; color: lib.accent
                Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: accRow.acc.name.charAt(0).toUpperCase(); color: "#0c0c12"; font.family: lib.fontName; font.pixelSize: 14; font.bold: true }
            }
            Text { textFormat: Text.PlainText;
                x: ava.visible ? 46 : 14; width: parent.width - x - 10
                anchors.verticalCenter: parent.verticalCenter
                elide: Text.ElideRight
                text: accRow.acc.state === "in" ? accRow.acc.name : accRow.acc.state === "busy" ? qsTr("Вхожу…") : accRow.acc.state === "choose" ? qsTr("Выбери аккаунт") : qsTr("Войти в YouTube Music")
                color: "#ececf4"; font.family: lib.fontName; font.pixelSize: 14; font.weight: Font.DemiBold
            }
            MouseArea { id: am2; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: accBox.open() }
        }
        Text { textFormat: Text.PlainText;       // репорт
            id: reportBtn
            anchors.bottom: parent.bottom
            x: 18
            width: parent.width - 36 - lookT.implicitWidth - 10       // широкий шрифт — помельче, чтобы подписи не слиплись
            fontSizeMode: Text.HorizontalFit; minimumPixelSize: 8
            height: 38
            verticalAlignment: Text.AlignVCenter
            text: qsTr("Сообщить")
            color: rm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0")
            font.family: lib.fontName; font.pixelSize: 13
            MouseArea { id: rm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { player.shotReady(lib.Window.window); reportBox.open() } }
        }

        Text { textFormat: Text.PlainText;       // настройки
            id: lookT
            anchors.right: parent.right; anchors.rightMargin: 18
            anchors.bottom: parent.bottom
            height: 38
            verticalAlignment: Text.AlignVCenter
            text: qsTr("Настройки")
            color: vm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0")
            font.family: lib.fontName; font.pixelSize: 13
            MouseArea { id: vm; anchors.fill: parent; anchors.leftMargin: -12; anchors.rightMargin: -12; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: lookBox.shown ? lookBox.close() : lookBox.open() }
        }

        ListView {
            id: artists
            visible: browser.files ? !browser.yt : !lists.visible
            anchors.top: nav.bottom
            anchors.topMargin: 10
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: updRow.visible ? updRow.top : accRow.top
            clip: true
            model: browser.artistsModel
            currentIndex: browser.artistRow
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { width: 6; policy: ScrollBar.AsNeeded }
            delegate: Rectangle {
                id: arow
                required property int index
                required property string label
                required property int n
                width: ListView.view.width
                height: index === 0 ? 0 : 34          // «все» — это «Моя музыка» выше
                visible: index > 0
                readonly property bool sel: index === browser.artistRow && index > 0 && browser.view === "grid"
                color: sel ? (player.fresh ? "#26ffffff" : Qt.alpha(lib.accent, 0.22)) : am.containsMouse ? "#12ffffff" : "transparent"
                Rectangle { width: 3; height: parent.height; color: lib.accent; visible: arow.sel }
                Text { textFormat: Text.PlainText;
                    x: 18
                    width: parent.width - 70
                    anchors.verticalCenter: parent.verticalCenter
                    text: arow.label
                    color: arow.sel ? "#ffffff" : "#c8c8d8"
                    font.family: lib.fontName
                    font.pixelSize: 14
                    font.bold: arow.index === 0
                    elide: Text.ElideRight
                }
                Text { textFormat: Text.PlainText;
                    anchors.right: parent.right
                    anchors.rightMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    text: arow.n
                    color: (player.fresh ? "#a4ffffff" : "#6a6a80")
                    font.pixelSize: 12
                }
                MouseArea {
                    id: am
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: { search.text = ""; browser.selectArtist(arow.index); grid.forceActiveFocus() }
                }
            }
        }
    }

    // ---------- шапка ----------
    Item {
        id: head
        anchors.top: parent.top
        anchors.topMargin: lib.topInset
        anchors.left: side.right
        anchors.right: parent.right
        // альбом: большая шапка; в маленьком окне — поменьше, чтобы влезли название и песни
        readonly property bool album: browser.view === "album" || browser.view === "artist"
        // 0 — маленькая, 1 — большая; зависит от места плавно, поэтому ничего не прыгает
        function bigAt(w) { return !album ? 0 : Math.max(0, Math.min(1, (w - 1060) / 200, (lib.height - 660) / 80)) }
        // пока едет очередь — ровно вместе с ней: по ширине шапка сжималась рывком за треть пути
        readonly property real big: lib.inset > 0 && lib.queueW > 0 ? bigAt(lib.wholeW) + (bigAt(lib.calmW) - bigAt(lib.wholeW)) * lib.inset / lib.queueW : bigAt(lib.width)
        function mix(a, b) { return a + (b - a) * big }
        // место под надписи и их размер, когда очередь доедет: в пути надписи только сдвигаются и уменьшаются
        readonly property real calmBig: bigAt(lib.calmW)
        readonly property real calmCol: Math.max(40, lib.calmW - side.width - headBtns.width - 48
            - (headThumb.visible ? headThumb.x + (84 + 116 * calmBig) * (1 + headThumb.peek) + 18 + 8 * (headDisc.can ? 1 : 0) : backBtn.visible ? backBtn.x + backBtn.width + 18 : 32))
        // тесно (узкое окно или рядом очередь) — кнопки короче: иначе они съедали название и накрывали «назад»
        readonly property bool tight: lib.calmW - side.width < (browser.pageId === "history" ? 800 : 700)
        function calmWidth(small) { return Math.floor(calmCol / (small + (1 - small) * calmBig)) }
        // все диски исполнителя: внизу шапки ряд кнопок; остальное в шапке — выше на половину его места
        readonly property bool discs: browser.view === "artist" && browser.pageId.startsWith("discs:")
        readonly property real extra: discs ? discsBar.height + 10 : 0
        height: (album ? mix(112, 236) : 96) + extra

        Text { textFormat: Text.PlainText;
            id: backBtn
            visible: browser.canBack
            x: 24
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: -head.extra / 2
            text: "‹"
            color: bm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#a0a0b8")
            font.pixelSize: 40
            MouseArea { id: bm; anchors.fill: parent; anchors.margins: -10; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: { browser.back(); lib.focusContent() } }
        }
        Platter {        // новый вид: пластинка выезжает из конверта, пока играет этот альбом
            id: headDisc
            objectName: "headDisc"
            readonly property bool can: player.fresh && head.album && browser.view === "album" && headThumb.visible
            property real out: can ? (browser.here && !player.paused && !player.ended ? 0.46 : 0.10) : 0
            Behavior on out { enabled: lib.visible; NumberAnimation { duration: 900; easing.type: Easing.InOutCubic } }
            visible: can
            width: headThumb.width * 0.955; height: width
            x: headThumb.x + headThumb.width * out + (headThumb.width - width) / 2
            anchors.verticalCenter: headThumb.verticalCenter
            scale: headThumb.scale
            transformOrigin: Item.Left
            source: can ? browser.albumThumb : ""
            accent: lib.accent
            turned: lib.spin
        }
        Image {
            id: headThumb
            readonly property real peek: headDisc.can ? 0.46 : 0       // место под выехавшую пластинку занято всегда: надписи не прыгают
            visible: head.album && status === Image.Ready
            x: backBtn.visible ? 64 : 28
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: -head.extra / 2
            width: head.mix(84, 200); height: width
            fillMode: Image.PreserveAspectFit
            mipmap: true
            source: head.album ? browser.albumThumb : ""
            asynchronous: true
            smooth: true
            scale: 0.6 + 0.4 * lib.fade   // «выпрыгивает» вместе с открытием альбома
        }
        Column {
            opacity: lib.fade
            transform: Translate { x: lib.slide * 0.6 }
            anchors.left: headThumb.visible ? headThumb.right : (backBtn.visible ? backBtn.right : parent.left)
            anchors.leftMargin: headThumb.visible ? 18 + (headDisc.can ? headThumb.width * headThumb.peek + 8 : 0) : (backBtn.visible ? 18 : 32)
            anchors.right: headBtns.left
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: -head.extra / 2
            spacing: 2
            Text { textFormat: Text.PlainText;
                transformOrigin: Item.TopLeft
                scale: head.mix(0.7, 1)
                width: head.calmWidth(0.7); height: implicitHeight * scale
                text: browser.loaded ? browser.header : qsTr("Читаю библиотеку…")
                color: "#ffffff"
                font.family: lib.fontName
                font.pixelSize: player.fresh ? 48 : 40
                fontSizeMode: player.fresh ? Text.HorizontalFit : Text.FixedSize; minimumPixelSize: 28       // длинное название сначала мельче, потом обрезается
                font.weight: Font.Bold
                elide: Text.ElideRight
            }
            Item {
                id: subRow
                transformOrigin: Item.TopLeft
                scale: head.mix(14 / 16, 1)
                width: head.calmWidth(14 / 16); height: subRest.implicitHeight * scale
                Text { textFormat: Text.PlainText      // имя — ссылка на исполнителя
                    id: subWho
                    objectName: "subWho"
                    visible: text !== ""
                    // не по implicitWidth: у первого альбома после запуска она оставалась 0, и имени не было видно
                    width: text === "" ? 0 : Math.min(Math.ceil(whoSize.advanceWidth) + 1, subRow.width)
                    TextMetrics { id: whoSize; font: subWho.font; text: browser.subWho }
                    text: browser.subWho
                    color: swm.containsMouse ? "#ffffff" : "#d4d4e0"
                    font.underline: swm.containsMouse
                    font.family: lib.fontName
                    font.pixelSize: 16
                    elide: Text.ElideRight
                    MouseArea { id: swm; anchors.fill: parent; anchors.topMargin: -3; anchors.bottomMargin: -3
                        hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.openSubWho() }
                }
                Text { textFormat: Text.PlainText
                    id: subRest
                    x: subWho.width
                    width: Math.max(0, subRow.width - x)
                    text: browser.sub.slice(browser.subWho.length)
                    color: (player.fresh ? "#c4ffffff" : "#b4b4c6")
                    font.family: lib.fontName
                    font.pixelSize: 16
                    elide: Text.ElideRight
                }
            }
            Text { textFormat: Text.PlainText;   // жанр и качество
                transformOrigin: Item.TopLeft
                scale: head.mix(13 / 14, 1)
                width: head.calmWidth(13 / 14); height: implicitHeight * scale
                visible: head.album && text !== ""
                topPadding: head.mix(2, 10)
                text: browser.info
                color: (player.fresh ? lib.mark : Qt.lighter(lib.accent, 1.5))
                font.family: lib.fontName
                font.pixelSize: 14
                elide: Text.ElideRight
            }
        }
        Row {
            id: headBtns
            anchors.right: parent.right
            anchors.rightMargin: 32
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: -head.extra / 2
            spacing: 10
            visible: browser.loaded
            MoodChip {       // записывать ли в историю аккаунта то, что играет здесь
                objectName: "keepBtn"
                visible: browser.pageId === "history"
                anchors.verticalCenter: parent.verticalCenter
                label: (browser.keepHistory ? "✓  " : "") + (head.tight ? qsTr("Запись") : qsTr("Записывать из ноты")); on: browser.keepHistory; accent: lib.accent; fontName: lib.fontName
                onClicked: browser.toggleKeepHistory()
            }
            Rectangle {      // обновить главную или список песен (F5)
                objectName: "refreshBtn"
                visible: browser.canRefresh
                width: 38; height: 38; radius: 19 * player.roundBtn
                color: fm.containsMouse ? "#30ffffff" : "#18ffffff"
                Item {       // круговая стрелка; крутится, пока обновляется
                    id: spinIcon
                    anchors.centerIn: parent
                    width: 20; height: 20
                    Shape {
                        anchors.fill: parent
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            strokeColor: "#e8e8f2"; strokeWidth: 2.2; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                            PathAngleArc { centerX: 10; centerY: 10; radiusX: 7; radiusY: 7; startAngle: 0; sweepAngle: 295 }
                        }
                        ShapePath {
                            strokeWidth: -1; fillColor: "#e8e8f2"
                            startX: 18.2; startY: 2.2
                            PathLine { x: 18.2; y: 9.2 }
                            PathLine { x: 11.2; y: 9.2 }
                            PathLine { x: 18.2; y: 2.2 }
                        }
                    }
                    RotationAnimation on rotation { running: browser.refreshing; loops: Animation.Infinite; from: 0; to: 360; duration: 900
                        onRunningChanged: if (!running) spinIcon.rotation = 0 }
                }
                MouseArea { id: fm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.refresh() }
            }
            Repeater {
                model: browser.view === "home" || head.discs || browser.pageId === "library" || browser.pageId === "mine" || browser.pageId.startsWith("found:") ? [] : [[qsTr("▶  Играть"), "play"], [qsTr("Перемешать"), "shuffle"]].concat(browser.tabsWho !== "" ? [[qsTr("Табы  ↗"), "tabs"]] : [])
                Rectangle {
                    required property var modelData
                    objectName: "head-" + modelData[1]
                    readonly property bool icon: head.tight && modelData[1] === "shuffle"
                    width: icon ? 44 : bt.implicitWidth + (head.tight ? 28 : 32)
                    height: 38
                    QIcon { visible: parent.icon; anchors.centerIn: parent; kind: "shuffle"; color: "#e0e0ee" }
                    radius: 19 * player.roundBtn
                    color: player.fresh ? (modelData[1] === "play" ? (hb.containsMouse ? Qt.lighter(lib.hot, 1.12) : lib.hot) : hb.containsMouse ? "#34ffffff" : "#1effffff")
                         : modelData[1] === "play" ? (hb.containsMouse ? Qt.lighter(lib.accent, 1.15) : lib.accent)
                                                   : (hb.containsMouse ? "#2c2c40" : "#20202e")
                    Text { textFormat: Text.PlainText;
                        id: bt
                        anchors.centerIn: parent
                        visible: !parent.icon
                        text: head.tight && modelData[1] === "play" ? "▶" : modelData[0]
                        color: modelData[1] === "play" ? player.fresh ? lib.hotInk : "#0c0c12" : "#e0e0ee"
                        font.family: lib.fontName
                        font.pixelSize: 14
                        font.bold: true
                    }
                    MouseArea { id: hb; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: if (modelData[1] === "shuffle") browser.shuffleSoon()
                        onClicked: modelData[1] === "play" ? browser.playAll() : modelData[1] === "tabs" ? browser.openTabs(browser.tabsWho) : browser.shuffle() }
                }
            }
        }
        Flow {          // что показать и в каком порядке
            id: discsBar
            objectName: "discsBar"
            visible: head.discs
            x: 24
            width: Math.max(200, lib.calmW - side.width - 48)
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 8
            spacing: 8
            Repeater {
                model: head.discs && browser.discsBoth ? [[qsTr("Все"), "all"], [qsTr("Альбомы"), "album"], [qsTr("Синглы"), "single"]] : []
                MoodChip { required property var modelData; objectName: "kind-" + modelData[1]
                    label: modelData[0]; on: browser.discsKind === modelData[1]; accent: lib.accent; fontName: lib.fontName
                    onClicked: browser.setDiscsKind(modelData[1]) }
            }
            Item { width: 16; height: 34; visible: browser.discsBoth }
            Repeater {
                model: [[qsTr("По популярности"), "pop"], [qsTr("По дате"), "date"], [qsTr("По названию"), "name"]]
                MoodChip { required property var modelData; objectName: "sort-" + modelData[1]
                    label: modelData[0]; on: browser.discsSort === modelData[1]; accent: lib.accent; fontName: lib.fontName
                    onClicked: browser.setDiscsSort(modelData[1]) }
            }
        }
    }

    // ---------- сетка альбомов ----------
    // Очередь выезжает — сетка раскладывается один раз (под меньший размер), а плитки едут и уменьшаются
    // одними сдвигами, ряд за рядом. Перекладывать её на каждом кадре нельзя: рывки до 140 мс.
    Item {
        id: gridBox
        visible: browser.view === "grid"
        anchors.left: side.right
        anchors.leftMargin: 20
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.top: head.bottom
        anchors.bottom: parent.bottom
        anchors.bottomMargin: lib.barH
        clip: true
    }
    onInsetTargetChanged: grid.squeeze()
    GridView {
        id: grid
        Swipe { parent: grid; z: -1; anchors.fill: parent; onGoRight: browser.back() }
        parent: gridBox
        opacity: lib.fade
        transform: Translate { y: lib.slide }
        height: parent.height
        width: cols * cellWidth + 1
        model: browser.gridModel
        readonly property real fullW: Math.round(lib.wholeW - gridBox.x - 12)     // место без очереди (от окна: сумма с inset на миг врёт, и столбцы скачут)
        readonly property int cols: Math.max(2, Math.floor(fullW / player.look.tile))
        property int gap: 360                                                    // сколько забирает очередь
        readonly property real bigW: Math.floor(fullW / cols)
        readonly property real smallW: Math.floor((fullW - gap) / cols)
        property bool small: false       // под какой размер разложено
        property real p: 0               // 0 — крупные, 1 — мелкие
        property real rBig: 0            // верхний ряд при крупных и при мелких
        property real rSmall: 0
        readonly property bool hot: lib.visible && browser.view === "grid"
        cellWidth: small ? smallW : bigW
        cellHeight: cellWidth + 58
        interactive: !squeezeAnim.running
        property bool busy: false
        property real wasH: 0
        property int wasCols: 0
        function topRow() {
            var i = indexAt(5, contentY + 2)
            var it = i >= 0 ? itemAtIndex(i) : null
            return it ? Math.floor(i / cols) + (contentY - it.y) / cellHeight : Math.max(0, (contentY - originY) / cellHeight)
        }
        function place(row) {
            var r = Math.floor(row + 0.001)
            positionViewAtIndex(Math.min(count - 1, r * cols), GridView.Beginning)
            if (row - r > 0.002) contentY = Math.min(contentY + (row - r) * cellHeight, originY + Math.max(0, contentHeight - height))
        }
        function lay(sm, row) {
            if (small === sm) return
            busy = true
            small = sm
            forceLayout()
            if (count > 0) place(row)
            busy = false
        }
        function squeeze() {
            var open = lib.insetTarget > 0
            if (open) gap = lib.insetTarget
            squeezeAnim.stop()
            if (!hot) return                      // не видно — переложится, когда откроют
            if (open && !small) {
                rBig = topRow()
                p = 0
                lay(true, rBig)
                rSmall = topRow()
            } else if (!open && small && p === 1) {
                rSmall = rBig = topRow()
            }
            if (small) { squeezeAnim.to = open ? 1 : 0; squeezeAnim.restart() }
        }
        onHotChanged: {
            squeezeAnim.stop()
            var open = lib.insetTarget > 0
            if (hot) lay(open, topRow())
            p = small ? 1 : 0
        }
        NumberAnimation {
            id: squeezeAnim
            target: grid; property: "p"; duration: 460
            onFinished: if (grid.p === 0) grid.lay(false, grid.rBig)
        }
        onCellHeightChanged: {                    // окно растянули — сверху остаётся тот же ряд
            if (wasH > 0 && !busy) {
                var row = Math.max(0, (contentY - originY) / wasH)
                if (wasCols !== cols) row = Math.floor(Math.floor(row) * wasCols / cols)
                forceLayout()
                contentY = originY + Math.max(0, Math.min(row * cellHeight, contentHeight - height))
            }
            wasH = cellHeight; wasCols = cols
        }
        cacheBuffer: 900               // ряды про запас: при сжатии они уже готовы
        reuseItems: true               // плитки переиспользуются, а не создаются заново
        boundsBehavior: Flickable.StopAtBounds
        keyNavigationWraps: false
        highlightFollowsCurrentItem: true
        highlightMoveDuration: 120
        ScrollBar.vertical: ScrollBar { parent: gridBox; anchors.right: parent.right; height: parent.height; width: 8; policy: ScrollBar.AsNeeded }
        Keys.onPressed: function (e) { lib.keyPressed(e) }
        Keys.onReturnPressed: browser.openTile(currentIndex)
        Keys.onEnterPressed: browser.openTile(currentIndex)
        Connections {
            target: browser.gridModel
            function onModelReset() {
                grid.currentIndex = browser.focusRow
                if (browser.focusRow > 0) grid.positionViewAtIndex(browser.focusRow, GridView.Center)
                else grid.positionViewAtBeginning()
            }
        }

        delegate: Item {
            id: tile
            Component.onCompleted: if (lib.justOpened && index < 30) tileIn.start()
            GridView.onPooled: { tileIn.stop(); opacity = 1; scale = 1 }
            SequentialAnimation {
                id: tileIn
                ScriptAction { script: { tile.opacity = 0; tile.scale = 0.92 } }
                PauseAnimation { duration: Math.max(0, Math.min(tile.index, 30)) * 16 }
                ParallelAnimation {
                    NumberAnimation { target: tile; property: "opacity"; to: 1; duration: 220; easing.type: Easing.OutCubic }
                    NumberAnimation { target: tile; property: "scale"; to: 1; duration: 280; easing.type: Easing.OutBack }
                }
            }
            required property int index
            required property string title
            required property string sub
            required property string kind
            required property bool playing
            required property string thumb
            required property real hue
            required property string who
            width: GridView.view.cellWidth
            height: GridView.view.cellHeight
            readonly property real s: width - 24
            // k: 1 — ещё крупная, 0 — уже мелкая; верхние ряды идут первыми, нижние следом (обратно — наоборот)
            readonly property int row: Math.floor(index / grid.cols)
            readonly property real k: {
                if (!grid.small || grid.p === 1) return 0
                var d = Math.max(0, Math.min(5, row - Math.floor(grid.rSmall))) * 0.07
                var u = Math.max(0, Math.min(1, (grid.p - d) / 0.65))
                return 1 - u * u * u * (u * (u * 6 - 15) + 10)
            }
            readonly property real grow: (grid.bigW - grid.smallW) * k
            readonly property real zoom: 1 + grow / s
            transform: Translate {
                x: (tile.index % grid.cols) * tile.grow
                y: tile.k === 0 ? 0 : ((tile.row - grid.rBig) * (grid.bigW + 58) - (tile.row - grid.rSmall) * (grid.smallW + 58)) * tile.k
            }
            readonly property bool focused: GridView.isCurrentItem && grid.activeFocus
            // новый вид: у играющего альбома и под мышью из конверта выглядывает пластинка
            readonly property bool open: player.fresh && (playing || over)
            readonly property bool over: ta.containsMouse || pb.containsMouse
            readonly property int way: index % grid.cols === grid.cols - 1 ? -1 : 1       // у правого края — влево, иначе обрежется
            z: open ? (over ? 2 : 1) : 0
            onOverChanged: lib.tint(tile, player.fresh && over ? thumb : "")
            Component.onDestruction: lib.tint(tile, "")
            property real out: open ? (over ? 0.30 : 0.22) : 0
            Behavior on out { NumberAnimation { duration: 340; easing.type: Easing.OutCubic } }
            Loader {
                active: player.fresh && (tile.open || tile.out > 0.001)
                x: 12 + tile.s * tile.zoom * (0.025 + tile.out * tile.way); y: 8 + tile.s * tile.zoom * 0.025
                width: tile.s * tile.zoom * 0.95; height: width
                sourceComponent: Platter { source: tile.thumb; pixels: 320; accent: lib.accent; turned: tile.playing ? lib.spin : 0 }
            }

            // стопка изданий — листы позади
            Repeater {
                model: tile.kind === "editions" || player.fresh && tile.kind === "collection" ? 2 : 0
                Rectangle {
                    required property int index
                    x: 12 + (2 - index) * 5; y: 8 - (2 - index) * 5
                    width: tile.s; height: tile.s
                    radius: 8 * player.roundCover
                    transform: Scale { xScale: tile.zoom; yScale: tile.zoom }
                    color: Qt.hsla(tile.hue, 0.25, 0.16 + 0.04 * index, 1)
                    border.color: "#3a3a50"
                }
            }
            Rectangle {
                id: art
                x: 12; y: 8
                width: tile.s; height: tile.s
                radius: 8 * player.roundCover
                color: Qt.hsla(tile.hue, 0.45, 0.2, 1)
                transform: Scale { xScale: tile.zoom; yScale: tile.zoom }
                scale: ta.containsMouse && !player.fresh ? 1.03 : 1
                Behavior on scale { NumberAnimation { duration: 140 } }
                Text { textFormat: Text.PlainText;
                    anchors.centerIn: parent
                    visible: img.status !== Image.Ready
                    text: tile.kind === "collection" ? "▦" : "♪"
                    color: Qt.hsla(tile.hue, 0.6, 0.7, 1)
                    font.pixelSize: 64; scale: tile.s * 0.32 / 64       // не font.pixelSize от ширины: рывок, см. Pic в HomeView
                }
                Art { id: img; objectName: "tileArt"; anchors.fill: parent; radius: art.radius; source: tile.thumb }
                Rectangle {   // рамка: играет / выбран клавишами
                    anchors.fill: parent
                    radius: 8 * player.roundCover
                    color: "transparent"
                    border.width: tile.playing && !player.fresh || tile.focused ? 3 : 0
                    border.color: tile.focused ? "#ffffff" : lib.accent
                }
                Rectangle {   // значок «играет»
                    visible: tile.playing && !player.fresh
                    anchors.left: parent.left; anchors.top: parent.top; anchors.margins: 8
                    width: 28; height: 28; radius: 14 * player.roundBtn
                    color: lib.accent
                    Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: "♪"; color: "#0c0c12"; font.pixelSize: 15; font.bold: true }
                }
                Rectangle {   // подпись «стопка» / «коллекция»
                    visible: tile.kind !== "album" && !player.fresh
                    anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 8
                    width: kt.implicitWidth + 14; height: 22; radius: 11 * player.roundBtn
                    color: Qt.rgba(0, 0, 0, 0.65)
                    Text { textFormat: Text.PlainText; id: kt; anchors.centerIn: parent; text: tile.kind === "editions" ? qsTr("❐ издания") : qsTr("▦ коллекция")
                        color: "#e8e8f0"; font.pixelSize: 11 }
                }
                Rectangle {   // ▶ при наведении — сразу играть
                    id: playBtn
                    anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 10
                    width: 44; height: 44; radius: 22 * player.roundBtn
                    color: player.fresh ? (pb.containsMouse ? Qt.lighter(lib.hot, 1.12) : lib.hot) : pb.containsMouse ? Qt.lighter(lib.accent, 1.2) : lib.accent
                    opacity: ta.containsMouse || pb.containsMouse ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 150 } }
                    Text { textFormat: Text.PlainText; anchors.centerIn: parent; anchors.horizontalCenterOffset: 2; text: "▶"; color: "#0c0c12"; font.pixelSize: 18 }
                    z: 2
                    MouseArea { id: pb; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: browser.playTile(tile.index) }
                }
                MouseArea {
                    id: ta
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: function (m) {
                        grid.currentIndex = tile.index
                        if (m.button === Qt.RightButton) { menu.openAt(ta, m, "tile", tile.index); return }
                        var go = lib.focusContent      // плитка исчезает вместе со страницей, и «lib» для неё уже нет
                        browser.openTile(tile.index); go()
                    }
                }
            }
            Text { textFormat: Text.PlainText;
                x: 12; y: art.y + art.height + 8
                transform: Translate { y: tile.grow }
                width: tile.s
                text: tile.title
                color: tile.playing ? (player.fresh ? lib.mark : Qt.lighter(lib.accent, 1.3)) : "#ececf4"
                font.family: lib.fontName
                font.pixelSize: 14
                font.bold: true
                elide: Text.ElideRight
            }
            Text { textFormat: Text.PlainText;
                x: 12; y: art.y + art.height + 28
                transform: Translate { y: tile.grow }
                width: tile.s
                objectName: "tileSub"
                text: tile.sub
                color: tsm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0")
                font.underline: tsm.containsMouse
                font.family: lib.fontName
                font.pixelSize: 12
                elide: Text.ElideRight
                MouseArea { id: tsm; width: Math.min(parent.width, parent.implicitWidth); height: parent.height
                    enabled: tile.who !== ""; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { var go = lib.focusContent; browser.act("tile", tile.index, "artist"); go() } }
            }
        }
    }

    // ---------- главная ----------
    HomeView {       // страница исполнителя — те же полки
        id: artistView
        objectName: "artistView"
        artistPage: true
        menu: lib.menu
        visible: browser.view === "artist"
        opacity: lib.fade
        transform: Translate { y: lib.slide }
        anchors.left: side.right
        property real keptW: 830
        onWidthChanged: if (visible) keptW = width
        width: visible ? lib.width - side.width : keptW            // место под очередь уже отнято у всей страницы (Main.qml)
        wholeW: lib.wholeW - side.width; queueW: lib.queueW
        anchors.top: parent.top; anchors.topMargin: lib.topInset + (visible ? head.height : 236)
        anchors.bottom: parent.bottom
        anchors.bottomMargin: lib.barH
        accent: lib.accent
        fontName: lib.fontName
        onKeyPressed: function (e) { lib.keyPressed(e) }
        Connections { target: browser; function onDiscsChanged() { artistView.positionViewAtBeginning() } }
    }
    HomeView {
        menu: lib.menu
        id: home
        objectName: "homeView"
        visible: browser.view === "home"
        opacity: lib.fade
        transform: Translate { y: lib.slide }
        anchors.left: side.right
        property real keptW: 830
        onWidthChanged: if (visible) keptW = width
        width: visible ? lib.width - side.width : keptW            // место под очередь уже отнято у всей страницы (Main.qml)
        wholeW: lib.wholeW - side.width; queueW: lib.queueW
        anchors.top: parent.top; anchors.topMargin: lib.topInset + (visible ? head.height : 96)
        anchors.bottom: parent.bottom
        anchors.bottomMargin: lib.barH
        accent: lib.accent
        fontName: lib.fontName
        onKeyPressed: function (e) { lib.keyPressed(e) }
    }

    LookBox {
        id: lookBox
        objectName: "lookBox"
        anchors.left: side.right
        property real keptW: 830              // закрытая ширину не меняет (как «Главная» ниже): иначе перекладывает надписи, пока едет очередь
        onWidthChanged: if (visible) keptW = width
        width: visible ? lib.width - side.width : keptW
        anchors.top: parent.top; anchors.topMargin: lib.topInset
        anchors.bottom: parent.bottom; anchors.bottomMargin: lib.barH
        z: 5
        accent: lib.accent
        fontName: lib.fontName
        onClosed: lib.focusContent()
        onKeyPressed: function (e) { lib.keyPressed(e) }
        Connections { target: browser; function onViewChanged() { if (!browser.itself) lookBox.close() } }       // открыли что-то слева
        Connections { target: player; function onPageChanged() { lookBox.close() } }
    }

    // ---------- вход ----------
    Popup {
        id: accBox
        objectName: "accBox"
        parent: lib
        anchors.centerIn: parent
        width: 460
        padding: 22
        modal: true
        focus: true
        background: Rectangle { radius: 12 * player.roundWin; color: "#161620"; border.color: "#30ffffff" }
        readonly property var acc: browser.accountObj
        property var found: []
        onAboutToShow: found = acc.browsers()
        onClosed: lib.focusContent()
        Connections { target: accBox.acc; function onSwitched() { if (accBox.acc.state === "in") accBox.close() } }
        component Pick: Rectangle {
            id: pick
            property string label
            property string note: ""
            signal clicked
            width: parent ? parent.width : 0; height: 44; radius: 10 * player.roundCard
            color: pkm.containsMouse ? Qt.alpha(lib.accent, 0.35) : "#18ffffff"
            Text { textFormat: Text.PlainText; x: 16; anchors.verticalCenter: parent.verticalCenter; width: parent.width * 0.6; elide: Text.ElideRight; text: pick.label
                color: "#ececf4"; font.family: lib.fontName; font.pixelSize: 15; font.weight: Font.DemiBold }
            Text { textFormat: Text.PlainText; anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; text: pick.note
                color: (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.family: lib.fontName; font.pixelSize: 12 }
            MouseArea { id: pkm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pick.clicked() }
        }
        contentItem: Column {
            spacing: 12
            readonly property string st: accBox.acc.state
            Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; color: "#ffffff"; font.family: lib.fontName; font.pixelSize: 20; font.bold: true
                text: parent.st === "in" ? accBox.acc.name : parent.st === "choose" ? qsTr("Какой аккаунт?") : qsTr("Войти в YouTube Music") }
            Text { textFormat: Text.PlainText; width: parent.width; wrapMode: Text.Wrap; color: (player.fresh ? "#c4ffffff" : "#b4b4c6"); font.family: lib.fontName; font.pixelSize: 13
                visible: parent.st !== "choose"
                text: parent.st === "in" ? (accBox.acc.handle ? accBox.acc.handle + "  ·  " : "") + qsTr("вход из ") + accBox.acc.browserName
                    : parent.st === "busy" ? qsTr("Читаю вход из ") + accBox.acc.browserName + "…"
                    : accBox.found.length ? qsTr("Выбери браузер, где ты уже вошёл в music.youtube.com. Нота возьмёт вход оттуда, пароль ей не нужен.") : accBox.acc.foxOnly ? qsTr("Нужен Firefox: войди в нём на music.youtube.com и открой это окошко снова.") : qsTr("Не нашёл ни одного браузера с профилем.") }
            Text { textFormat: Text.PlainText; width: parent.width; wrapMode: Text.Wrap; visible: accBox.acc.foxOnly && parent.st === "out"; color: (player.fresh ? "#c4ffffff" : "#b4b4c6"); font.family: lib.fontName; font.pixelSize: 13
                text: qsTr("В Windows это работает только с Firefox: Chrome, Edge и Brave не отдают вход другим программам.") }
            Text { textFormat: Text.PlainText; width: parent.width; wrapMode: Text.Wrap; visible: accBox.acc.error !== "" && parent.st === "out"; text: accBox.acc.error
                color: "#ff9d8a"; font.family: lib.fontName; font.pixelSize: 13 }
            Repeater { model: parent.st === "out" ? accBox.found : []
                Pick { required property var modelData; label: modelData.name; onClicked: accBox.acc.login(modelData.id) } }
            Repeater { model: parent.st === "choose" ? accBox.acc.choices : []
                Pick { required property var modelData; required property int index; label: modelData.name; note: modelData.handle; onClicked: accBox.acc.choose(index) } }
            Pick { visible: parent.st === "in"; label: qsTr("Выйти"); note: qsTr("в браузере вход останется"); onClicked: { accBox.acc.logout(); accBox.close() } }
            Text { textFormat: Text.PlainText; width: parent.width; wrapMode: Text.Wrap; color: (player.fresh ? "#a4ffffff" : "#7a7a90"); font.family: lib.fontName; font.pixelSize: 12; visible: parent.st === "out"
                text: qsTr("Вход хранится только в памяти, на диск не пишется. Доступ неофициальный: YouTube его не одобряет и в теории может ограничить аккаунт.") }
        }
    }

    // ---------- репорт ----------
    Popup {
        id: reportBox
        objectName: "reportBox"
        parent: lib
        anchors.centerIn: parent
        width: 460
        padding: 22
        modal: true
        focus: true
        background: Rectangle { radius: 12 * player.roundWin; color: "#161620"; border.color: "#30ffffff" }
        property string kind: "problem"
        readonly property bool brief: kind === "idea" || kind === "other"      // журнал не нужен
        readonly property var asks: ({ problem: qsTr("Что случилось? Можно пару слов"), idea: qsTr("Что добавить или поменять?"), complaint: qsTr("Что не нравится?"), other: qsTr("Пиши что угодно") })
        onOpened: { kind = "problem"; words.text = ""; words.forceActiveFocus() }
        onClosed: { player.shotEnd(); lib.focusContent() }
        function send() { player.report(words.text, kind); close() }
        contentItem: Column {
            spacing: 12
            Text { textFormat: Text.PlainText; text: qsTr("Сообщить"); color: "#ffffff"; font.family: lib.fontName; font.pixelSize: 20; font.bold: true }
            Flow {
                width: parent.width; spacing: 8
                Repeater {
                    model: [["problem", qsTr("Проблема")], ["idea", qsTr("Предложение")], ["complaint", qsTr("Жалоба")], ["other", qsTr("Другое")]]
                    Rectangle {
                        required property var modelData
                        readonly property bool on: reportBox.kind === modelData[0]
                        objectName: "rkind-" + modelData[0]
                        width: kt.implicitWidth + 24; height: 32; radius: 16 * player.roundBtn
                        color: on ? lib.accent : km.containsMouse ? "#2c2c40" : "#20202e"
                        Text { textFormat: Text.PlainText; id: kt; anchors.centerIn: parent; text: modelData[1]; color: parent.on ? "#0c0c12" : "#e0e0ee"
                            font.family: lib.fontName; font.pixelSize: 13; font.bold: parent.on }
                        MouseArea { id: km; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: { reportBox.kind = modelData[0]; words.forceActiveFocus() } }
                    }
                }
            }
            Rectangle {
                width: parent.width; height: 96; radius: 8 * player.roundCard; color: "#18ffffff"
                border.color: words.activeFocus ? lib.accent : "#20ffffff"
                TextArea { id: words; objectName: "reportWords"; anchors.fill: parent; wrapMode: TextArea.Wrap; color: "#ececf4"
                    placeholderText: reportBox.asks[reportBox.kind]; placeholderTextColor: (player.fresh ? "#c4ffffff" : "#8a8aa0")
                    Keys.onPressed: function (e) { if (e.matches(StandardKey.Paste) && player.shotPaste()) e.accepted = true }
                    font.family: lib.fontName; font.pixelSize: 14; background: null }
                DropArea { anchors.fill: parent; onEntered: function (d) { d.accepted = d.hasUrls }
                    onDropped: function (d) { player.shotFiles(d.urls); d.accept() } }
            }
            Row {       // снимок: кнопка, а когда он есть — маленькая картинка с крестиком
                width: parent.width; spacing: 12
                Rectangle {
                    objectName: "shotBtn"
                    visible: player.shotPic === ""
                    width: shotTxt.implicitWidth + 24; height: 32; radius: 16 * player.roundBtn
                    color: sm.containsMouse ? "#2c2c40" : "#20202e"
                    Text { textFormat: Text.PlainText; id: shotTxt; anchors.centerIn: parent; text: qsTr("Снимок ноты"); color: "#e0e0ee"; font.family: lib.fontName; font.pixelSize: 13 }
                    MouseArea { id: sm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { player.shotOwn(); words.forceActiveFocus() } }
                }
                Image {
                    id: shotImg
                    objectName: "shotImg"
                    visible: player.shotPic !== ""
                    source: player.shotPic
                    width: 144; height: 90; fillMode: Image.PreserveAspectFit; horizontalAlignment: Image.AlignLeft; smooth: true; mipmap: true
                    Rectangle {
                        objectName: "shotX"
                        x: shotImg.paintedWidth - 26; y: (shotImg.height - shotImg.paintedHeight) / 2 + 4; width: 22; height: 22; radius: 11
                        color: sx.containsMouse ? "#e0404058" : "#c0101018"
                        Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: "✕"; color: "#ffffff"; font.pixelSize: 12 }
                        MouseArea { id: sx; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: { player.shotDrop(); words.forceActiveFocus() } }
                    }
                }
                Text { textFormat: Text.PlainText; anchors.verticalCenter: parent.verticalCenter; wrapMode: Text.Wrap; color: (player.fresh ? "#c4ffffff" : "#9a9aac"); font.family: lib.fontName; font.pixelSize: 12
                    width: parent.width - parent.spacing - (shotImg.visible ? shotImg.width : shotTxt.implicitWidth + 24)
                    text: shotImg.visible ? qsTr("Глянь, нет ли на снимке личного: имени, плейлистов. Сам он никуда не уходит.") : qsTr("или вставь свой: Ctrl+V либо перетащи в поле картинку") }
            }
            Text { textFormat: Text.PlainText; width: parent.width; wrapMode: Text.Wrap; color: (player.fresh ? "#c4ffffff" : "#9a9aac"); font.family: lib.fontName; font.pixelSize: 12
                text: reportBox.brief ? qsTr("Соберу файл: твои слова и версия системы. Файл сам никуда не уходит — вставь его в чат.")
                    : qsTr("Соберу файл: система, версии, что играло и журнал ноты. Пароли, куки и почта туда не попадают. Файл сам никуда не уходит — вставь его в чат.") }
            Row {
                anchors.right: parent.right
                spacing: 10
                Repeater {
                    model: [[qsTr("Отмена"), false], [qsTr("Собрать"), true]]
                    Rectangle {
                        required property var modelData
                        width: rt.implicitWidth + 32; height: 36; radius: 18 * player.roundBtn
                        color: modelData[1] ? (rb.containsMouse ? Qt.lighter(lib.accent, 1.15) : lib.accent) : (rb.containsMouse ? "#2c2c40" : "#20202e")
                        Text { textFormat: Text.PlainText; id: rt; anchors.centerIn: parent; text: modelData[0]; color: modelData[1] ? "#0c0c12" : "#e0e0ee"
                            font.family: lib.fontName; font.pixelSize: 14; font.bold: true }
                        MouseArea { id: rb; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: modelData[1] ? reportBox.send() : reportBox.close() }
                    }
                }
            }
        }
    }

    // ---------- песни (альбом / поиск) ----------
    ListView {
        id: tracks
        Swipe { parent: tracks; z: -1; anchors.fill: parent; onGoRight: browser.back() }
        visible: browser.view === "album" || browser.view === "search"
        opacity: lib.fade
        transform: Translate { y: lib.slide }
        anchors.left: side.right
        anchors.leftMargin: 24
        // ширина списка от очереди не зависит: строки уже (rowW), а исполнитель и время едут общими сдвигами
        width: lib.wholeW - side.width - 48
        readonly property real rowW: lib.calmW - side.width - 48
        Translate { id: whoShift; x: lib.slack * (browser.view === "search" ? 0.57 : 0.72) }
        Translate { id: durShift; x: lib.slack }
        FontMetrics { id: whoFm; font.family: lib.fontName; font.pixelSize: 13 }
        anchors.top: head.bottom
        anchors.bottom: parent.bottom
        anchors.bottomMargin: lib.barH
        clip: true
        model: browser.tracksModel
        header: Item {     // лучшее совпадение: исполнитель, коллекция или альбом
            width: tracks.rowW + lib.slack
            readonly property bool on: browser.view === "search" && !!browser.card.title
            height: (on ? bestCard.height + 18 : 0) + (kinds.visible ? 48 : 0)
            onHeightChanged: Qt.callLater(tracks.positionViewAtBeginning)     // иначе карточка прячется выше списка
            BestCard { id: bestCard; y: kinds.visible ? 48 : 0; width: parent.on ? parent.width - 12 : 800; visible: parent.on }
            Row {          // что искать на YouTube
                id: kinds
                objectName: "foundKinds"
                visible: browser.foundKinds.length > 0
                x: 2; spacing: 8
                Repeater { model: browser.foundKinds
                    MoodChip { required property string modelData; required property int index
                        label: modelData; accent: lib.accent; fontName: lib.fontName
                        on: browser.foundKind === ["", "songs", "videos", "-"][index]; onClicked: browser.setFoundKind(index) } }
            }
        }
        section.property: "sect"
        section.delegate: Item {     // «В словах песни» — перед найденным по тексту
            required property string section
            width: ListView.view.width
            height: section ? 46 : 0
            Text { textFormat: Text.PlainText;
                visible: parent.section !== ""
                x: 14; anchors.bottom: parent.bottom; anchors.bottomMargin: 8
                text: parent.section
                color: "#ffffff"
                font.family: lib.fontName; font.pixelSize: 18; font.weight: Font.Bold
            }
        }
        boundsBehavior: Flickable.StopAtBounds
        highlightMoveDuration: 100
        ScrollBar.vertical: ScrollBar { width: 8; policy: ScrollBar.AsNeeded; transform: Translate { x: -lib.inset } }
        Keys.onPressed: function (e) { lib.keyPressed(e) }
        Keys.onReturnPressed: browser.playTrack(currentIndex)
        Keys.onEnterPressed: browser.playTrack(currentIndex)
        Connections {
            target: browser.tracksModel
            property int row: -1          // какая песня была верхней и насколько уехала под край
            property real off: 0
            function onModelAboutToBeReset() {
                var y = tracks.contentY
                row = y - tracks.originY < 20 ? -1 : tracks.indexAt(20, y + 1)
                if (row < 0 && y - tracks.originY >= 20) row = tracks.indexAt(20, y + 50)
                var it = row < 0 ? null : tracks.itemAtIndex(row)
                off = it ? y - it.y : 0
            }
            function back(r, o) { tracks.positionViewAtIndex(r, ListView.Beginning); tracks.contentY += o - (tracks.contentY - tracks.itemAtIndex(r).y) }
            function onModelReset() {
                tracks.currentIndex = 0
                if (!browser.quiet) { tracks.positionViewAtBeginning(); return }
                var r = row < 0 ? -1 : row + browser.quietShift          // свежая «История» подменила прежнюю: что читали, то и на экране
                if (r < 0 || r >= tracks.count) { tracks.positionViewAtBeginning(); return }
                back(r, off); Qt.callLater(back, r, off)
            }
        }
        delegate: Rectangle {
            id: trow
            Component.onCompleted: if (lib.justOpened && index < 25) rowIn.start()
            SequentialAnimation {
                id: rowIn
                ScriptAction { script: { trow.opacity = 0; trowShift.x = 18 } }
                PauseAnimation { duration: Math.max(0, Math.min(trow.index, 25)) * 18 }
                ParallelAnimation {
                    NumberAnimation { target: trow; property: "opacity"; to: 1; duration: 220; easing.type: Easing.OutCubic }
                    NumberAnimation { target: trowShift; property: "x"; to: 0; duration: 260; easing.type: Easing.OutCubic }
                }
            }
            transform: Translate { id: trowShift }
            required property int index
            required property int no
            required property string title
            required property string artist
            required property string album      // только в поиске: альбом — своя ссылка
            required property string tail       // год, просмотры
            required property string dur
            required property bool playing
            required property int disc
            required property string words     // строка текста, где нашлось
            required property string pic
            readonly property real textX: browser.rowPics ? 122 : 74        // откуда начинается название
            width: tracks.rowW + (tinted ? lib.slack : 0)      // тянется только там, где видна подложка
            // новый вид: исполнитель альбома уже назван в шапке — в строках только другие имена
            readonly property string who: player.fresh && browser.view === "album" && artist === browser.subWho ? "" : artist
            readonly property bool tinted: playing || focused || rm.containsMouse
            height: trow.words ? 58 : browser.rowPics ? 50 : 44
            radius: 8 * player.roundCard
            readonly property real calm: tracks.rowW - textX - 90      // место под надписи (см. calmW)
            readonly property bool focused: ListView.isCurrentItem && tracks.activeFocus
            color: playing ? (player.fresh ? "#26ffffff" : Qt.alpha(lib.accent, 0.18)) : focused ? "#1effffff" : rm.containsMouse ? "#12ffffff" : "transparent"
            Text { textFormat: Text.PlainText;
                x: 14; width: 44
                anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignRight
                PauseMark { visible: trow.playing && player.paused; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; color: (player.fresh ? lib.mark : lib.accent) }
                text: trow.playing ? (player.paused ? "" : "♪") : (trow.disc ? trow.disc + "." : "") + trow.no
                color: trow.playing ? (player.fresh ? lib.mark : lib.accent) : (player.fresh ? "#a4ffffff" : "#6a6a80")
                font.pixelSize: 13
            }
            Loader {         // мини-обложка
                active: browser.rowPics
                x: 72; width: 38; height: 38
                anchors.verticalCenter: parent.verticalCenter
                sourceComponent: Rectangle {
                    radius: 6 * player.roundCover; color: "#14ffffff"
                    Text { textFormat: Text.PlainText; anchors.centerIn: parent; visible: rpic.status !== Image.Ready; text: "♪"; color: "#50ffffff"; font.pixelSize: 14 }
                    Image {
                        id: rpic
                        objectName: "rowPic"
                        anchors.fill: parent
                        source: trow.pic; asynchronous: true; mipmap: true
                        fillMode: Image.PreserveAspectCrop         // у видео картинка широкая — середина
                        opacity: status === Image.Ready ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: 180 } }
                        layer.enabled: status === Image.Ready
                        layer.effect: ShaderEffect { fragmentShader: "shaders/corners.frag.qsb"; property real radius: 6 * player.roundCover; property size res: Qt.size(38, 38) }
                    }
                }
            }
            Text { textFormat: Text.PlainText;
                x: trow.textX
                width: trow.calm * (browser.view === "search" ? 0.55 : 0.7)
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: trow.words ? -10 : 0
                text: trow.title
                color: trow.playing ? (player.fresh ? lib.mark : Qt.lighter(lib.accent, 1.3)) : "#ececf4"
                font.family: lib.fontName
                font.pixelSize: 15
                elide: Text.ElideRight
            }
            Text {
                visible: trow.words !== ""
                x: trow.textX; y: 32
                width: trow.calm * 0.55
                text: "«" + trow.words + "»"
                textFormat: Text.PlainText
                color: (player.fresh ? lib.mark : Qt.lighter(lib.accent, 1.5))
                font.family: lib.fontName
                font.pixelSize: 13
                font.italic: true
                elide: Text.ElideRight
            }
            Item {      // исполнитель · альбом · год: первые два — отдельные ссылки (области — ниже, поверх строки)
                id: whoBox
                x: trow.textX + trow.calm * (browser.view === "search" ? 0.57 : 0.72)
                transform: whoShift
                readonly property real full: trow.calm * (browser.view === "search" ? 0.43 : 0.28)
                width: full - (rowHover.hovered ? 62 : 0)
                height: parent.height
                readonly property real gap: trow.who && trow.album ? Math.ceil(whoFm.advanceWidth(" · ")) : 0
                readonly property real wholeWho: trow.who ? Math.ceil(whoFm.advanceWidth(trow.who)) + 1 : 0
                readonly property real wholeAlb: trow.album ? Math.ceil(whoFm.advanceWidth(trow.album)) + 1 : 0
                // не помещаются оба — имени не меньше половины места; от наведения не зависит, иначе альбом уезжает из-под курсора
                readonly property real whoW: Math.min(wholeWho, trow.album ? Math.max(full / 2, full - gap - wholeAlb) : width)
                readonly property real albX: whoW + gap
                readonly property real albW: Math.max(0, Math.min(wholeAlb, width - albX))
                WhoText { objectName: "rowWho"; width: whoBox.whoW; text: trow.who
                    color: whoM.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.underline: whoM.containsMouse }
                WhoText { visible: whoBox.gap > 0; x: whoBox.whoW; text: " · " }
                WhoText { objectName: "rowAlbum"; x: whoBox.albX; width: whoBox.albW; text: trow.album
                    color: albM.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.underline: albM.containsMouse }
                WhoText { x: whoBox.albX + whoBox.albW; width: Math.max(0, whoBox.width - x); visible: trow.tail !== "" && width > 12
                    text: (x > 0 ? " · " : "") + trow.tail }
            }
            Text { textFormat: Text.PlainText;
                x: tracks.rowW - 16 - width
                transform: durShift
                anchors.verticalCenter: parent.verticalCenter
                text: trow.dur
                color: (player.fresh ? "#c4ffffff" : "#8a8aa0")
                font.pixelSize: 13
            }
            MouseArea {
                id: rm
                onContainsMouseChanged: {
                    browser.hover(containsMouse ? trow.index : -1)
                    if (containsMouse) lib.hoverRow = trow.index
                    else if (lib.hoverRow === trow.index) lib.hoverRow = -1
                }
                Component.onDestruction: if (lib.hoverRow === trow.index) lib.hoverRow = -1
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onClicked: function (m) {
                    tracks.currentIndex = trow.index
                    if (m.button === Qt.RightButton) menu.openAt(rm, m, "track", trow.index)
                    else browser.playTrack(trow.index)
                }
            }
            MouseArea {      // имя — ссылка на исполнителя
                id: whoM
                transform: whoShift
                x: whoBox.x; width: whoBox.whoW; height: parent.height
                hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                acceptedButtons: Qt.LeftButton
                onClicked: browser.act("track", trow.index, "artist")
            }
            MouseArea {      // альбом — ссылка на альбом
                id: albM
                transform: whoShift
                x: whoBox.x + whoBox.albX; width: whoBox.albW; height: parent.height
                hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                acceptedButtons: Qt.LeftButton
                onClicked: browser.act("track", trow.index, "album")
            }
            HoverHandler { id: rowHover }
            z: rowHover.hovered ? 1 : 0          // подсказка — поверх соседней строки
            Row {     // при наведении: играть следующей / в конец очереди
                visible: rowHover.hovered
                anchors.right: parent.right; anchors.rightMargin: 62
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                Repeater {
                    model: [["next", qsTr("Играть следующей")], ["end", qsTr("В конец очереди")]]
                    Item {
                        id: qb
                        required property var modelData
                        width: 30; height: 30
                        QIcon { anchors.centerIn: parent; kind: qb.modelData[0]
                            color: qbm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#a8a8bc")
                            scale: qbm.pressed ? 0.85 : qbm.containsMouse ? 1.15 : 1
                            Behavior on scale { NumberAnimation { duration: 120 } } }
                        MouseArea { id: qbm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: browser.act("track", trow.index, qb.modelData[0]) }
                        Rectangle {     // подсказка: у первой строки — снизу, чтобы не обрезалась
                            visible: qbm.containsMouse
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: trow.index === 0 ? 34 : -30
                            width: tip.implicitWidth + 20; height: 26; radius: 8 * player.roundWin; color: "#e6101018"
                            Text { textFormat: Text.PlainText; id: tip; anchors.centerIn: parent; text: qb.modelData[1]; color: "#ececf4"; font.family: lib.fontName; font.pixelSize: 12 }
                        }
                    }
                }
            }
        }
    }

    Text { textFormat: Text.PlainText;
        visible: tracks.visible && browser.tracksModel.count === 0
        anchors.centerIn: tracks; anchors.horizontalCenterOffset: -lib.inset / 2
        text: browser.view === "album" ? (browser.busy ? qsTr("загружаю…") : "") : browser.yt && browser.busy ? qsTr("ищу в YouTube Music…") : qsTr("ничего не нашлось")
        color: (player.fresh ? "#a4ffffff" : "#6a6a80")
        font.pixelSize: 16
    }

    // ---------- карточка в поиске ----------
    component WhoText: Text { textFormat: Text.PlainText; anchors.verticalCenter: parent ? parent.verticalCenter : undefined
        color: (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.family: lib.fontName; font.pixelSize: 13; elide: Text.ElideRight }
    component Rounded: Item {     // картинка со скруглёнными углами (радиус = половина — круг)
        id: rd
        property url source
        property real radius: 8 * player.roundCover
        Image { id: rdImg; anchors.fill: parent; source: rd.source; asynchronous: true; mipmap: true; visible: false }
        ShaderEffect {
            anchors.fill: parent
            visible: rdImg.status === Image.Ready
            fragmentShader: "shaders/corners.frag.qsb"
            property var source: rdImg
            property real radius: rd.radius
            property size res: Qt.size(width, height)
        }
    }
    // ---------- что искали раньше: выезжает из-под поиска ----------
    MouseArea {      // нажали мимо — спрятать; само нажатие идёт дальше, куда целились
        anchors.fill: parent; z: 59
        enabled: asked.shown; visible: enabled
        acceptedButtons: Qt.AllButtons
        onPressed: function (m) {
            m.accepted = false
            var s = mapToItem(search, m.x, m.y)
            if (!(s.x >= 0 && s.y >= 0 && s.x < search.width && s.y < search.height)) lib.focusContent()
        }
    }
    Rectangle {
        id: asked
        objectName: "asked"
        property bool want: false
        property int cur: -1            // выбранная стрелками
        readonly property int count: askedList.count
        readonly property bool hint: count === 0 && search.text === ""        // ещё ничего не искали — сказать об этом, а не молчать
        readonly property bool shown: want && (count > 0 || hint)
        property real open: shown ? 1 : 0
        Behavior on open { NumberAnimation { duration: asked.shown ? 340 : 180; easing.type: Easing.InOutCubic } }
        property int rows: 0            // пока прячется, помнит прежнюю высоту
        onCountChanged: { if (count > 0) rows = count; cur = Math.min(cur, count - 1) }
        property real full: hint ? 44 : rows * 36 + 12 + 34
        Behavior on full { enabled: asked.open > 0.99; NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        function wake() {
            cur = -1
            browser.showAsked(search.selectedText === search.text ? "" : search.text)
            want = true
        }
        function pick(i) {
            var q = askedList.itemAtIndex(i).q
            search.text = q; searchTimer.stop()
            browser.search(q); lib.focusContent()
        }
        z: 60
        x: search.x; y: search.y + search.height + 6 - 10 * (1 - open)
        width: search.width; height: full * open
        visible: open > 0.01
        opacity: Math.min(1, open * 1.6)
        clip: true
        radius: 10 * player.roundCard
        color: Qt.tint("#15151c", Qt.alpha(search.tone, 0.2))
        border.width: 1; border.color: Qt.alpha(Qt.lighter(search.tone, 1.2), 0.55)
        MouseArea { anchors.fill: parent; hoverEnabled: true }        // под списком ничего не нажимать
        Text { textFormat: Text.PlainText;
            visible: asked.hint; x: 14; width: parent.width - 28; height: 44; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
            text: qsTr("Здесь будет, что ты искал"); color: (player.fresh ? "#c4ffffff" : "#9a9ab0"); font.family: lib.fontName; font.pixelSize: 13
        }
        ListView {
            id: askedList
            x: 6; y: 6; width: parent.width - 12; height: asked.rows * 36
            interactive: false
            model: browser.askedModel
            remove: Transition { ParallelAnimation {
                NumberAnimation { property: "opacity"; to: 0; duration: 140 }
                NumberAnimation { property: "x"; to: 40; duration: 160; easing.type: Easing.InCubic } } }
            displaced: Transition { NumberAnimation { property: "y"; duration: 200; easing.type: Easing.OutCubic } }
            delegate: Item {
                id: ask
                required property int index
                required property string q
                width: ListView.view.width; height: 36
                readonly property bool hot: am3.containsMouse || xm3.containsMouse || asked.cur === index
                // строки догоняют панель одна за другой
                readonly property real p: Math.max(0, Math.min(1, asked.open * (1 + asked.rows * 0.09) - index * 0.09))
                Item {
                    width: parent.width; height: parent.height
                    opacity: ask.p; x: -14 * (1 - ask.p)
                    Rectangle { anchors.fill: parent; anchors.margins: 1; radius: 7 * player.roundCard; color: ask.hot ? Qt.alpha(lib.accent, 0.32) : "transparent" }
                    QIcon { x: 8; anchors.verticalCenter: parent.verticalCenter; kind: "clock"; scale: 0.85; color: (player.fresh ? "#c4ffffff" : "#8a8aa0") }
                    Text { x: 34; width: parent.width - 34 - 30; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight
                        text: ask.q; textFormat: Text.PlainText; color: ask.hot ? "#ffffff" : "#d0d0de"; font.family: lib.fontName; font.pixelSize: 14 }
                    MouseArea { id: am3; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: asked.pick(ask.index) }
                    Item {       // убрать один запрос
                        visible: ask.hot; anchors.right: parent.right; width: 30; height: parent.height
                        QIcon { anchors.centerIn: parent; kind: "x"; scale: 0.65; color: xm3.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#9a9ab0") }
                        MouseArea { id: xm3; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.dropAsked(ask.index) }
                    }
                }
            }
        }
        Text { textFormat: Text.PlainText;
            objectName: "askedClear"
            visible: !asked.hint
            x: 14; y: asked.full - 32; height: 24; verticalAlignment: Text.AlignVCenter
            opacity: Math.max(0, asked.open * 2 - 1)
            text: qsTr("Очистить историю"); color: clm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.family: lib.fontName; font.pixelSize: 12
            MouseArea { id: clm; anchors.fill: parent; anchors.margins: -4; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.clearAsked() }
        }
    }

    component Pill: Rectangle {
        id: pill
        property string label
        property bool main: false
        signal clicked
        signal near
        width: pt.implicitWidth + 32; height: 38; radius: 19 * player.roundBtn
        color: main ? (pm.containsMouse ? Qt.lighter(lib.accent, 1.15) : lib.accent) : (pm.containsMouse ? "#30ffffff" : "#14ffffff")
        border.width: main ? 0 : 1
        border.color: "#38ffffff"
        Text { textFormat: Text.PlainText; id: pt; anchors.centerIn: parent; text: pill.label; color: pill.main ? "#0c0c12" : "#ececf4"
            font.family: lib.fontName; font.pixelSize: 14; font.bold: true }
        MouseArea { id: pm; anchors.fill: parent; hoverEnabled: true; onEntered: pill.near(); cursorShape: Qt.PointingHandCursor; onClicked: pill.clicked() }
    }
    component BestCard: Item {
        id: card
        readonly property var c: browser.card
        readonly property bool tight: lib.calmW - side.width < 700        // тесно — без трёх песен справа (они и так ниже) и с короткими кнопками
        readonly property var songs: tight ? [] : c.songs || []
        readonly property bool album: c.kind === "album"
        readonly property real leftW: songs.length ? width * 0.5 : width
        height: album ? 132 : 208
        function open() { browser.openCard(); search.text = ""; lib.focusContent() }

        Rectangle { anchors.fill: parent; radius: 14 * player.roundCard; color: "#18ffffff" }
        Rounded { anchors.fill: parent; radius: 14 * player.roundCard; source: card.c.blur || "" }
        MouseArea { id: cm; width: card.leftW; height: parent.height; hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            cursorShape: Qt.PointingHandCursor
            onClicked: function (m) { if (m.button === Qt.RightButton) menu.openAt(cm, m, "card", 0); else card.open() } }
        Rounded {
            id: pic
            x: 18
            anchors.verticalCenter: parent.verticalCenter
            width: card.album ? 100 : 116; height: width
            radius: (card.album ? 8 : width / 2) * player.roundCover
            source: card.c.thumb || ""
        }
        Column {
            anchors.left: pic.right
            anchors.leftMargin: 18
            width: (card.album ? albBtns.x : card.leftW) - x - 20
            anchors.verticalCenter: parent.verticalCenter
            spacing: 3
            Text { textFormat: Text.PlainText; width: parent.width; text: (card.c.title || "") + (cm.containsMouse ? "  ›" : ""); color: "#ffffff"; elide: Text.ElideRight
                font.family: lib.fontName; font.pixelSize: 23; font.weight: Font.Bold }
            Text { textFormat: Text.PlainText; width: parent.width; text: card.c.sub || ""; color: csm.containsMouse ? "#ffffff" : "#c4c4d2"; elide: Text.ElideRight
                objectName: "cardSub"
                font.underline: csm.containsMouse; font.family: lib.fontName; font.pixelSize: 14
                MouseArea { id: csm; width: Math.min(parent.width, parent.implicitWidth); height: parent.height
                    enabled: !!card.c.who; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { browser.act("card", 0, "artist"); search.text = ""; lib.focusContent() } } }
            Item { width: 1; height: 8; visible: !card.album }
            Row {
                visible: !card.album
                spacing: 10
                Pill { main: true; label: qsTr("▶  Играть"); onClicked: browser.playCard(false) }
                Pill { label: qsTr("Перемешать"); onNear: browser.shuffleSoon(); onClicked: browser.playCard(true) }
            }
        }
        Row {
            id: albBtns
            visible: card.album
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            Pill { main: true; label: card.tight ? "▶" : qsTr("▶  Играть"); onClicked: browser.playCard(false) }
            Pill { visible: !card.tight; label: qsTr("Перемешать"); onNear: browser.shuffleSoon(); onClicked: browser.playCard(true) }
        }
        Column {     // три песни справа
            x: card.leftW
            width: card.width - x - 10
            anchors.verticalCenter: parent.verticalCenter
            Repeater {
                model: card.songs
                Rectangle {
                    id: song
                    required property int index
                    required property var modelData
                    width: parent.width; height: 62; radius: 10 * player.roundCard
                    color: sm.containsMouse ? "#1cffffff" : "transparent"
                    Rounded { x: 8; anchors.verticalCenter: parent.verticalCenter; width: 48; height: 48; radius: 6 * player.roundCover; source: song.modelData.thumb }
                    Column {
                        x: 70; width: parent.width - 80
                        anchors.verticalCenter: parent.verticalCenter
                        Text { textFormat: Text.PlainText; width: parent.width; text: song.modelData.title; color: "#ffffff"; elide: Text.ElideRight
                            font.family: lib.fontName; font.pixelSize: 15; font.weight: Font.DemiBold }
                        Text { textFormat: Text.PlainText; width: parent.width; text: song.modelData.sub; color: (player.fresh ? "#c4ffffff" : "#b4b4c6"); elide: Text.ElideRight
                            font.family: lib.fontName; font.pixelSize: 13 }
                    }
                    MouseArea { id: sm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: browser.playCardSong(song.index) }
                }
            }
        }
    }
}
