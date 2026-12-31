import QtQuick
import QtQuick.Controls.Basic

// Главная: полки YouTube Music в нашем виде. Песни рядами по четыре, остальное — карточками
ListView {
    id: home
    property color accent: "#2c8c98"
    // надписи цвета обложки: в новом виде фон яркий, и сам цвет на нём терялся бы (красное на красном)
    readonly property color mark: player.fresh ? Qt.hsla(Math.max(0, accent.hslHue), accent.hslSaturation < 0.08 ? 0 : 0.95, 0.80, 1) : Qt.lighter(accent, 1.5)
    property string fontName: "Noto Sans"
    signal keyPressed(var e)
    property var menu
    property bool artistPage: false
    readonly property int pad: 32
    // Очередь выезжает — ширина меняется каждый кадр. Считать по ней нельзя: число карточек скачет, и они раздуваются.
    // Поэтому размеры считаются для двух крайних положений, а между ними плавно перетекают.
    property real wholeW: width          // ширина без очереди
    property real queueW: 0              // сколько занимает открытая очередь
    readonly property real opened: queueW > 0 ? Math.max(0, Math.min(1, (wholeW - width) / queueW)) : 0
    function colsAt(w) { return Math.max(2, Math.floor((w - pad * 2 + 20) / (player.look.tile - 5))) }
    function cardAt(w) { return (w - pad * 2 + 20) / colsAt(w) - 20 }        // ровно столько карточек, сколько влезает целиком
    function songAt(w) { return (w - pad * 2) / Math.max(1, Math.round((w - pad * 2) / 380)) }
    readonly property real card: cardAt(wholeW) * (1 - opened) + cardAt(wholeW - queueW) * opened
    readonly property real songW: songAt(wholeW) * (1 - opened) + songAt(wholeW - queueW) * opened
    // полка целиком (библиотека): столбцов всегда одинаково, иначе альбомы на ходу перескакивают из ряда в ряд.
    // Раскладка — сразу под итоговый размер, а в пути карточки едут и уменьшаются сдвигами
    readonly property int fullCols: colsAt(wholeW)
    function cellAt(w) { return (w - pad * 2 + 20) / fullCols }
    // Под какую ширину разложена полка, решает она сама (shelf.calmW). Все разом — это 10–27 мс в первом кадре, рывок на старте;
    // поэтому полки переходят по одной за кадр, сверху вниз: очередь тронулась — wave растёт, закрылась — убывает.
    property int wave: 0
    property int waveTop: 0
    readonly property int waves: 12
    onOpenedChanged: if (opened > 0 && wave === 0 || opened === 0 && wave === waves) waveTop = Math.max(0, indexAt(5, contentY + 5))
    FrameAnimation { running: home.opened > 0 ? home.wave < home.waves : home.wave > 0
        onTriggered: home.wave = !home.visible ? (home.opened > 0 ? home.waves : 0) : home.wave + (home.opened > 0 ? 1 : -1) }
    property var shownAll: ({})          // где нажали «Показать все»: обновилась или вернулись — не сворачивать
    Connections {                        // «назад» — туда же, где листали
        target: home.artistPage ? browser : null
        function onLeaving() { if (home.visible) browser.keepSpot(home.contentY - home.originY) }
        function onSpot(y) { if (y > 0) home.buildAll(); home.toSpot(y); Qt.callLater(home.toSpot, y) }
    }
    Connections { target: browser; function onToTop(page) { if (page === home.artistPage) home.positionViewAtBeginning() } }
    // Карточки строятся понемногу, верхние первыми: все разом — это 50–70 мс, и страница открывалась с заминкой (30.12)
    property bool atOnce: false          // «назад» к середине страницы — сразу все, иначе там мелькнёт пустое
    property bool building: false
    function buildAll() { atOnce = true; for (var i = 0; i < count; i++) { var s = itemAtIndex(i); if (s) s.built = s.every } }
    FrameAnimation { running: home.building
        onTriggered: {
            var left = 8
            for (var pass = 0; pass < 2; pass++)               // сначала то, что на экране
                for (var i = 0; i < home.count && left > 0; i++) {
                    var s = home.itemAtIndex(i)
                    if (!s || s.built >= s.every || pass === 0 && (s.y > home.contentY + home.height || s.y + s.height < home.contentY)) continue
                    var n = Math.min(left, s.total - s.built)
                    left -= n
                    s.built = s.built + n >= s.total ? s.every : s.built + n
                }
            if (left > 0) home.building = false
        } }
    // Постояли на месте — ссылки на песни, что видны, взять заранее: нажмёшь, и звук сразу
    Timer { id: near; interval: 900
        onTriggered: {
            if (!home.visible) return
            var got = []
            for (var i = 0; i < home.count; i++) {
                var s = home.itemAtIndex(i)
                if (s && s.songs && s.y + s.height - 60 > home.contentY && s.y + 100 < home.contentY + home.height) got.push([s.index, s.firstSeen(), s.seen()])
            }
            browser.nearHome(got)
        } }
    onContentYChanged: near.restart()
    onContentHeightChanged: near.restart()
    onVisibleChanged: if (visible) near.restart()
    Connections { target: home.model; function onDataChanged() { near.restart() } function onModelReset() { home.atOnce = false; near.restart() } }
    function toSpot(y) { forceLayout(); contentY = originY + y; forceLayout(); contentY = originY + Math.max(0, Math.min(y, contentHeight - height)) }
    clip: true
    opacity: browser.moodBusy && !artistPage ? 0.45 : 1
    Behavior on opacity { NumberAnimation { duration: 180 } }
    model: artistPage ? browser.artistModel : browser.homeModel
    boundsBehavior: Flickable.StopAtBounds
    cacheBuffer: 1200
    Swipe { parent: home; z: -1; anchors.fill: parent; onGoRight: browser.back() }
    ScrollBar.vertical: ScrollBar { width: 8; policy: ScrollBar.AsNeeded }
    Keys.onPressed: function (e) {
        if (e.key === Qt.Key_Down) flick(0, -1400)
        else if (e.key === Qt.Key_Up) flick(0, 1400)
        else home.keyPressed(e)
    }

    header: Item {          // настроения: «Грусть», «В дороге»…
        width: home.width
        visible: !home.artistPage && browser.homeMoods.length > 0
        height: visible ? moods.height + 16 : 0
        onHeightChanged: if (home.contentY <= home.originY + 80 || home.contentY < 80) Qt.callLater(home.positionViewAtBeginning)     // иначе ряд прячется выше
        Flickable {          // всегда один ряд: в два он складывался рывком, и вся страница прыгала; не влезло — колёсиком вбок
            id: moods
            objectName: "homeMoods"
            y: 2; width: parent.width; height: 34; leftMargin: home.pad; rightMargin: home.pad
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            contentWidth: moodRow.width; contentHeight: height
            Row { id: moodRow; spacing: 8
                Repeater { model: browser.homeMoods
                    MoodChip { required property string modelData; label: modelData; on: browser.homeMood === modelData; accent: home.accent; fontName: home.fontName
                        opacity: on && browser.moodBusy ? 0.6 : 1; onClicked: browser.setHomeMood(modelData) } } }
            readonly property real end: Math.max(-home.pad, moodRow.width - width + home.pad)
            onEndChanged: if (contentX > end) contentX = end
            flickDeceleration: 700
            SideWheel { parent: moods; anchors.fill: parent; z: 1; plain: true; enabled: moods.end > -home.pad
                onMoved: function (d) { moods.cancelFlick(); moods.contentX = Math.max(-home.pad, Math.min(moods.end, moods.contentX - d)) } }
        }
    }
    footer: Item {
        width: home.width
        height: note.visible ? 120 : 24
        Column {
            id: note
            visible: home.artistPage ? browser.busy : browser.homeState !== "ok"
            anchors.centerIn: parent
            spacing: 12
            Text { textFormat: Text.PlainText; anchors.horizontalCenter: parent.horizontalCenter; color: (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.family: home.fontName; font.pixelSize: 15
                text: home.artistPage ? qsTr("загружаю…") : browser.homeState === "error" ? qsTr("Главная не загрузилась — проверь сеть") : qsTr("Загружаю главную…") }
            Rectangle {
                visible: !home.artistPage && browser.homeState === "error"
                anchors.horizontalCenter: parent.horizontalCenter
                width: 150; height: 36; radius: 18 * player.roundBtn; color: rm.containsMouse ? Qt.lighter(home.accent, 1.15) : home.accent
                Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: qsTr("Ещё раз"); color: "#0c0c12"; font.family: home.fontName; font.pixelSize: 14; font.bold: true }
                MouseArea { id: rm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.loadHome() }
            }
        }
    }

    component Arrow: Rectangle {
        property string label
        property bool can: true
        signal clicked
        width: 32; height: 32; radius: 16 * player.roundBtn
        color: am.containsMouse && can ? "#30ffffff" : "#14ffffff"
        opacity: can ? 1 : 0.35
        Text { textFormat: Text.PlainText; anchors.centerIn: parent; anchors.verticalCenterOffset: -2; text: parent.label; color: "#ffffff"; font.pixelSize: 22 }
        MouseArea { id: am; anchors.fill: parent; hoverEnabled: true; onClicked: if (parent.can) parent.clicked() }
    }
    component Pic: Rectangle {      // обложка со скруглением и ▶ при наведении
        id: pic
        property alias source: im.source
        property bool hot: false
        property bool playing: false
        property real btn: 44
        property bool mix: false          // рядом с ▶ — «перемешать»
        signal play
        signal shuffle
        radius: 8 * player.roundCover
        color: "#1cffffff"
        // Размер букв НЕ привязывать к ширине: очередь едет — размер новый на каждом кадре, и система каждый раз заново ищет, в каком из
        // шрифтов есть ♪. Когда шрифтов тысячи, это 10–15 мс на кадр (28.12). Буквы постоянные, а величину меняет scale.
        Text { textFormat: Text.PlainText; anchors.centerIn: parent; visible: im.status !== Image.Ready; text: "♪"; color: "#50ffffff"; font.pixelSize: 64; scale: parent.width * 0.32 / 64 }
        Art { id: im; anchors.fill: parent; radius: pic.radius }
        Rectangle {   // рамка и значок «играет»
            anchors.fill: parent
            radius: pic.radius
            color: "transparent"
            border.width: pic.playing ? (pic.btn < 40 ? 2 : 3) : 0
            border.color: home.accent
        }
        Rectangle {
            visible: pic.playing && pic.btn >= 40
            anchors.left: parent.left; anchors.top: parent.top; anchors.margins: 8
            width: 28; height: 28; radius: 14 * player.roundBtn
            color: home.accent
            Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: "♪"; color: "#0c0c12"; font.pixelSize: 15; font.bold: true }
        }
        Rectangle {
            anchors.right: pic.btn < 40 ? undefined : parent.right; anchors.bottom: pic.btn < 40 ? undefined : parent.bottom; anchors.margins: 10
            anchors.centerIn: pic.btn < 40 ? parent : undefined
            width: pic.btn; height: width; radius: (width / 2) * player.roundBtn
            color: pm.containsMouse ? Qt.lighter(home.accent, 1.2) : home.accent
            opacity: pic.hot || pm.containsMouse ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 150 } }
            Text { textFormat: Text.PlainText; anchors.centerIn: parent; anchors.horizontalCenterOffset: 1; text: "▶"; color: "#0c0c12"; font.pixelSize: pic.btn * 0.4 }
            MouseArea { id: pm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pic.play() }
        }
        Rectangle {
            objectName: "mixBtn"
            visible: pic.mix && opacity > 0
            anchors.right: parent.right; anchors.rightMargin: 62; anchors.bottom: parent.bottom; anchors.bottomMargin: 13
            width: 38; height: 38; radius: 19 * player.roundBtn
            color: xm.containsMouse ? "#f0303040" : "#d0181822"
            opacity: pic.hot || pm.containsMouse || xm.containsMouse ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 150 } }
            QIcon { anchors.centerIn: parent; kind: "shuffle"; color: "#ffffff" }
            MouseArea { id: xm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pic.shuffle() }
        }
    }

    delegate: Item {
        id: shelf
        required property int index
        required property string title
        required property bool songs
        required property var items
        required property var full             // библиотека: полка целиком, рядами
        property bool all: !!home.shownAll[browser.pageId + title]
        // верхние видимые — первыми; те, что выше экрана, — последними
        readonly property int order: index >= home.waveTop ? Math.min(home.waves - 2, index - home.waveTop) : home.waves - 1
        readonly property real calmW: order < home.wave ? home.wholeW - home.queueW : home.wholeW
        readonly property real calmCell: home.cellAt(calmW)
        readonly property real calmCard: home.cardAt(calmW)
        readonly property real calmSongW: home.songAt(calmW)
        // на странице всех дисков исполнителя — без предела: ради всех туда и пришли
        readonly property int cap: home.artistPage && browser.pageId.startsWith("discs:") ? 100000 : 60          // сразу строить сотни карточек — рывок
        readonly property bool list: songs && home.artistPage       // песни исполнителя — списком, как в альбоме
        readonly property int every: 1000000
        readonly property int number: items.length
        readonly property string firstKind: number > 0 ? items[0].kind : ""
        readonly property int total: Math.min(number, songs ? 40 : full ? cap : 12)        // дальше края экрана карточек всё равно нет
        property int built: 0                  // сколько карточек уже можно строить
        Component.onCompleted: { if (home.atOnce) built = every; else home.building = true }
        function firstSeen() { return row.line ? Math.round(row.pos / row.step) * row.lines : 0 }
        function seen() { return row.line ? Math.max(1, Math.round(row.viewAt(home.width) / row.step)) * row.lines : 10 }
        Connections { target: row; enabled: shelf.songs; function onPosChanged() { near.restart() } }
        width: home.width
        height: 46 + row.height + 28
        Text { textFormat: Text.PlainText;
            x: home.pad
            width: shelf.calmW - home.pad * 2 - (shelf.firstKind === "own" ? 260 : 90)
            height: 40
            verticalAlignment: Text.AlignVCenter
            text: shelf.title
            color: "#ffffff"
            font.family: home.fontName; font.pixelSize: 24; font.weight: Font.Bold
            elide: Text.ElideRight
        }
        Row {
            id: arrows
            anchors.right: parent.right; anchors.rightMargin: home.pad
            y: 4
            spacing: 8
            visible: row.line && row.maxPos > 1
            Arrow { label: "‹"; can: row.pos > 1; onClicked: row.go(-1) }
            Arrow { label: "›"; can: row.pos < row.maxPos - 1; onClicked: row.go(1) }
        }
        Text { textFormat: Text.PlainText;
            visible: !!shelf.full && !shelf.all && shelf.number > shelf.cap
            anchors.right: parent.right; anchors.rightMargin: home.pad; y: 12
            text: qsTr("Показать все (") + shelf.number + ")"
            color: alm.containsMouse ? "#ffffff" : (player.fresh ? home.mark : Qt.lighter(home.accent, 1.5)); font.family: home.fontName; font.pixelSize: 14; font.bold: true
            MouseArea { id: alm; anchors.fill: parent; anchors.margins: -8; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { home.shownAll[browser.pageId + shelf.title] = true; shelf.all = true } }
        }
        Text { textFormat: Text.PlainText;               // своя музыка в «Библиотеке»: сотни альбомов стрелками не пролистать
            objectName: "ownAll"
            visible: shelf.firstKind === "own"
            anchors.right: parent.right; anchors.rightMargin: home.pad + 96; y: 12
            text: qsTr("Показать все (") + shelf.number + ")"
            color: owm.containsMouse ? "#ffffff" : (player.fresh ? home.mark : Qt.lighter(home.accent, 1.5)); font.family: home.fontName; font.pixelSize: 14; font.bold: true
            MouseArea { id: owm; anchors.fill: parent; anchors.margins: -8; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.selectArtist(0) }
        }
        Text { textFormat: Text.PlainText;               // альбомы и синглы исполнителя — все на одной странице
            objectName: "discsAll"
            visible: home.artistPage && shelf.number > 0 && !!shelf.items[0].more
            anchors.right: parent.right; anchors.rightMargin: home.pad + (arrows.visible ? 96 : 0); y: 12
            text: qsTr("Все") + "  ›"
            color: dcm.containsMouse ? "#ffffff" : (player.fresh ? home.mark : Qt.lighter(home.accent, 1.5)); font.family: home.fontName; font.pixelSize: 14; font.bold: true
            MouseArea { id: dcm; anchors.fill: parent; anchors.margins: -8; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.openDiscs(shelf.index) }
        }
        GridView {
            id: row
            x: home.pad; y: 46
            width: shelf.full ? shelf.calmCell * home.fullCols + 1 : parent.width - home.pad * 2 + (shelf.songs ? 0 : 20)
            readonly property real card: shelf.full ? shelf.calmCell - 20 : shelf.calmCard
            // насколько карточка на экране больше разложенной
            readonly property real grow: shelf.songs ? 0 : shelf.full ? (home.cellAt(home.width) - shelf.calmCell) : home.card - shelf.calmCard
            flow: shelf.full ? GridView.FlowLeftToRight : GridView.FlowTopToBottom
            readonly property int lines: shelf.full ? Math.ceil(count / home.fullCols) : shelf.songs ? Math.min(shelf.list ? 10 : 4, shelf.number) : 1
            // Полка в ряд: сетка от очереди НЕ меняется (её шаг — для окна без очереди), иначе Qt сам двигает прокрутку и карточки
            // прыгают. Где карточка на экране, решают step (шаг сейчас) и pos (сколько пролистано) — одной формулой в Translate.
            readonly property bool line: !shelf.full && !shelf.list
            function stepAt(w) { return shelf.songs ? home.songAt(w) : home.cardAt(w) + 20 }
            function viewAt(w) { return w - home.pad * 2 + (shelf.songs ? 0 : 20) }
            readonly property int cols: lines > 0 ? Math.ceil(count / lines) : 0
            readonly property real step: line ? (shelf.songs ? home.songW : home.card + 20) : cellWidth
            property real at: 0            // какая колонка слева (дробная, пока едет)
            function stop(w) { return Math.max(0, Math.min(at * stepAt(w), cols * stepAt(w) - viewAt(w))) }
            readonly property real pos: !line || at <= 0 ? 0 : home.opened === 0 ? stop(home.wholeW) : stop(home.wholeW) * (1 - home.opened) + stop(home.wholeW - home.queueW) * home.opened
            readonly property real maxPos: line ? Math.max(0, cols * step - viewAt(home.width)) : 0
            readonly property real base: line ? pos * cellWidth / step : 0
            function settle() { if (line && Math.abs(contentX - base) > 0.01) contentX = base }
            onBaseChanged: settle()
            onContentXChanged: settle()
            rightMargin: line ? width : 0; displayMarginEnd: line ? 500 : 0      // карточки у правого края нужны и когда шаг уже
            cellWidth: shelf.list ? shelf.calmW - home.pad * 2 : line ? stepAt(home.wholeW) : card + 20
            cellHeight: shelf.songs ? 60 : (line ? home.cardAt(home.wholeW) : card) + 68
            height: shelf.songs ? cellHeight * lines : (card + grow + 68) * lines
            clip: !shelf.full
            boundsBehavior: Flickable.StopAtBounds
            interactive: false            // колёсико листает страницу, полку — стрелки, тачпад вбок и мышка (потянуть)
            model: shelf.full && !shelf.all ? shelf.items.slice(0, shelf.cap) : shelf.items
            cacheBuffer: 600
            function go(d) {
                var to = Math.round((pos + d * width) / step), last = Math.ceil(maxPos / step - 0.01)
                slide.stop(); fly.stop(); at = pos / step
                slide.to = Math.max(0, Math.min(last, to)); slide.start()
            }
            NumberAnimation { id: slide; target: row; property: "at"; duration: 420; easing.type: Easing.OutCubic }
            function shift(d) {         // на столько точек вбок; у края стоит
                slide.stop(); fly.stop()
                at = Math.max(0, Math.min(maxPos, pos - d)) / step
            }
            // отпустили мышку на ходу — полка летит дальше и плавно встаёт
            NumberAnimation { id: fly; target: row; property: "at"; duration: 900; easing.type: Easing.OutCubic }
            function toss(v) {
                if (Math.abs(v) < 80) return
                fly.to = Math.max(0, Math.min(maxPos, pos - Math.max(-6000, Math.min(6000, v)) * 0.3)) / step
                fly.start()
            }
            SideWheel { parent: row; anchors.fill: parent; z: 1; enabled: row.line && row.maxPos > 1; onMoved: function (d) { row.shift(d) } }
            DragHandler {
                enabled: row.line && row.maxPos > 1
                target: null; yAxis.enabled: false
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad | PointerDevice.TouchScreen
                property real was: 0
                onActiveChanged: if (active) { was = 0; slide.stop(); fly.stop() } else row.toss(centroid.velocity.x)
                onActiveTranslationChanged: if (active) { row.shift(activeTranslation.x - was); was = activeTranslation.x }
            }
            delegate: Item {
                id: cell
                required property int index
                required property var modelData
                readonly property int col: Math.floor(index / row.lines)
                width: row.line ? (shelf.songs ? shelf.calmSongW : shelf.calmCard + 20) : row.cellWidth; height: row.cellHeight
                transform: Translate { x: row.line ? cell.col * (row.step - row.cellWidth) + row.contentX - row.pos : shelf.full ? row.grow * (cell.index % home.fullCols) : 0; y: shelf.full ? row.grow * Math.floor(cell.index / home.fullCols) : 0 }
                readonly property bool noAlbum: !!modelData.plays && width < 620     // узко: число прослушиваний важнее альбома
                readonly property bool cur: player.title !== "" && (modelData.kind === "song" ? player.title === modelData.title && player.artist === (modelData.by || modelData.sub)
                                                                              : (modelData.kind === "album" || modelData.kind === "own") && player.album === modelData.title)
                Loader { anchors.fill: parent; active: cell.index < shelf.built; sourceComponent: Item {
                Rectangle { visible: shelf.songs; anchors.fill: parent; anchors.rightMargin: 12; anchors.margins: 2; radius: 8 * player.roundCard; color: cm.containsMouse ? "#14ffffff" : "transparent" }
                MouseArea { id: cm; anchors.fill: parent; anchors.rightMargin: shelf.songs ? 0 : 20; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onContainsMouseChanged: if (shelf.songs) browser.hoverHome(shelf.index, containsMouse ? cell.index : -1)
                    onClicked: function (m) {
                        if (m.button === Qt.RightButton) home.menu.openAt(cm, m, "home:" + shelf.index, cell.index)
                        else browser.openHome(shelf.index, cell.index)
                    } }
                Repeater {          // плейлист — стопкой, как издания в «Моей музыке»
                    model: cell.modelData.kind === "playlist" ? 2 : 0
                    Rectangle {
                        required property int index
                        x: (2 - index) * 5; y: 10 - (2 - index) * 5
                        width: row.card; height: row.card
                        transform: Scale { xScale: 1 + row.grow / row.card; yScale: xScale }
                        radius: 8 * player.roundCover
                        color: Qt.hsla(home.accent.hslHue, 0.25, 0.16 + 0.05 * index, 1)
                        border.color: "#30ffffff"
                    }
                }
                Pic {
                    id: art
                    x: shelf.list ? 58 : shelf.songs ? 8 : 0; y: shelf.songs ? 8 : 10
                    playing: cell.cur
                    scale: !shelf.songs && cell.modelData.kind !== "playlist" && (cm.containsMouse || hot) ? 1.03 : 1
                    Behavior on scale { NumberAnimation { duration: 140 } }
                    width: shelf.songs ? 44 : row.card; height: width
                    transform: Scale { xScale: shelf.songs ? 1 : 1 + row.grow / row.card; yScale: xScale }
                    radius: cell.modelData.round ? width / 2 * Math.min(1, player.roundCover) : (shelf.songs ? 4 : 8) * player.roundCover
                    btn: shelf.songs ? 28 : 44
                    source: cell.modelData.pic
                    hot: cm.containsMouse
                    onPlay: browser.playHome(shelf.index, cell.index)
                    mix: cell.modelData.kind === "playlist" || cell.modelData.kind === "album" || cell.modelData.kind === "own"
                    onShuffle: browser.shuffleHome(shelf.index, cell.index)
                }
                Text { textFormat: Text.PlainText; visible: shelf.list; width: 40; height: parent.height; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                    text: cell.cur ? (player.paused ? "" : "♪") : cell.index + 1; color: cell.cur ? (player.fresh ? home.mark : home.accent) : (player.fresh ? "#a4ffffff" : "#6a6a80"); font.pixelSize: 13
                    PauseMark { visible: shelf.list && cell.cur && player.paused; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; color: home.accent } }
                Text { id: albT; visible: shelf.list && !cell.noAlbum; 
                    transform: Translate { x: (home.width - shelf.calmW) * 0.57 }
                    x: 118 + (parent.width - 208) * 0.57; width: (parent.width - 208) * 0.43 - (cellHover.hovered ? 62 : 0); height: parent.height; verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight; textFormat: Text.PlainText; text: shelf.list ? (cell.modelData.song.album || "") : ""
                    color: am.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.underline: am.containsMouse; font.family: home.fontName; font.pixelSize: 13
                    MouseArea { id: am; width: Math.min(parent.width, parent.implicitWidth); height: parent.height; enabled: shelf.list; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: browser.act("home:" + shelf.index, cell.index, "album") } }
                Text { textFormat: Text.PlainText; visible: shelf.list; 
                    transform: Translate { x: home.width - shelf.calmW }
                    anchors.right: parent.right; anchors.rightMargin: 22; height: parent.height; verticalAlignment: Text.AlignVCenter
                    text: shelf.list && cell.modelData.song.duration ? Math.floor(cell.modelData.song.duration / 60) + ":" + ("0" + Math.floor(cell.modelData.song.duration % 60)).slice(-2) : ""
                    color: (player.fresh ? "#c4ffffff" : "#8a8aa0"); font.pixelSize: 13 }
                HoverHandler { id: cellHover }
                Row {     // при наведении: играть следующей / в конец очереди
                    visible: shelf.list && cellHover.hovered
                    transform: Translate { x: home.width - shelf.calmW }
                    anchors.right: parent.right; anchors.rightMargin: 68; anchors.verticalCenter: parent.verticalCenter; spacing: 6
                    Repeater { model: shelf.list ? ["next", "end"] : []
                        Item { id: qb; required property string modelData; width: 30; height: 30
                            QIcon { anchors.centerIn: parent; kind: qb.modelData; color: qbm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#a8a8bc") }
                            MouseArea { id: qbm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: browser.act("home:" + shelf.index, cell.index, qb.modelData) } } }
                }
                Column {
                    x: shelf.list ? 118 : shelf.songs ? 66 : 2
                    y: shelf.list ? (cell.modelData.plays ? 11 : 20) : shelf.songs ? 9 : row.card + 18 + row.grow
                    width: shelf.list ? (parent.width - 118 - 90) * (cell.noAlbum ? 1 : 0.55) : shelf.songs ? parent.width - 66 - 24 : row.card - 4
                    spacing: 1
                    Text { width: parent.width; elide: Text.ElideRight; text: cell.modelData.title; textFormat: Text.PlainText; horizontalAlignment: cell.modelData.round ? Text.AlignHCenter : Text.AlignLeft
                        color: cell.cur ? (player.fresh ? home.mark : Qt.lighter(home.accent, 1.5)) : "#ececf4"; font.family: home.fontName; font.pixelSize: 14; font.weight: Font.DemiBold }
                    Text { visible: !shelf.list || !!cell.modelData.plays; width: parent.width; horizontalAlignment: cell.modelData.round ? Text.AlignHCenter : Text.AlignLeft; elide: Text.ElideRight; textFormat: Text.PlainText
                        // на плитке не видно, песня это или альбом: у альбомов слово уже есть, у песни пишем сами
                        text: (!shelf.songs && cell.modelData.kind === "song" ? qsTr("Трек") + (cell.modelData.sub ? " · " : "") : "") + cell.modelData.sub
                        color: sm.containsMouse ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#9a9aac"); font.underline: sm.containsMouse; font.family: home.fontName; font.pixelSize: 12
                        MouseArea { id: sm; width: Math.min(parent.width, parent.implicitWidth); height: parent.height      // у песни и альбома имя — ссылка
                            enabled: cell.modelData.kind === "song" || (cell.modelData.kind === "album" && !!cell.modelData.who_id); hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: browser.act("home:" + shelf.index, cell.index, "artist") } }
                }
                } }
            }
        }
    }
}
