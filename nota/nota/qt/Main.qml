import QtQuick
import QtQuick.Window
import QtQuick.Shapes
import Nota

Window {
    id: win
    // в Windows окно больше экрана так и вылезет за край; в Linux его поджимает сам рабочий стол
    readonly property bool onWin: Qt.platform.os === "windows"
    width: onWin ? Math.min(1400, Screen.desktopAvailableWidth - 40) : 1400
    height: onWin ? Math.min(900, Screen.desktopAvailableHeight - 40) : 900
    minimumWidth: 900
    minimumHeight: 640
    visible: true
    title: player.title ? player.title + " — " + player.artist : "nota"
    // рамка своя: шапка прозрачная, под ней тот же фон-обложка (системная всегда серая)
    flags: Qt.Window | Qt.FramelessWindowHint
    color: "transparent"           // чтобы углы были скруглёнными
    property color bg: player.bg
    Behavior on bg { ColorAnimation { duration: 700 } }
    readonly property bool fullScr: visibility === Window.FullScreen
    readonly property bool floating: visibility === Window.Windowed
    readonly property int headH: fullScr ? 0 : 40

    property color accent: player.accent
    Behavior on accent { ColorAnimation { duration: 700 } }      // цвет переливается вместе с обложкой
    readonly property bool zenPage: player.page === "zen"
    // «только визуализатор»: в zen панель внизу как в библиотеке (мини-обложка, название, полоса)
    readonly property bool vizFull: zenPage && (player.clip.on ? player.clip.isFull : player.view === "viz" && player.vizFull)
    readonly property bool bigBar: zenPage && !vizFull
    property real pull: 0          // взмах вбок по тачпаду (Swipe.qml): -1…1, у края показывается стрелка
    property bool swiped: false
    readonly property bool noGlide: swiped || volArea.containsMouse || scrub.containsMouse       // громкость сама катиться не должна (glide.py)
    // 0 — панель библиотеки, 1 — панель zen; всё в ней плавно едет между двумя раскладками
    property real big: bigBar ? 1 : 0
    Behavior on big { NumberAnimation { duration: 340; easing.type: Easing.InOutCubic } }
    function mix(a, b) { return a + (b - a) * big }
    // ---------- новый вид (player.fresh) ----------
    // сочный цвет обложки и его сосед по кругу: волна, круглая кнопка. У серой обложки цвета нет — и они светло-серые
    readonly property bool grey: accent.hslSaturation < 0.08
    readonly property color hotA: grey ? "#c9c9d4" : Qt.hsla(Math.max(0, accent.hslHue), Math.max(accent.hslSaturation, 0.78), 0.60, 1)
    readonly property color hotB: grey ? "#ffffff" : Qt.hsla((Math.max(0, accent.hslHue) + 0.075) % 1, Math.max(accent.hslSaturation, 0.85), 0.66, 1)
    readonly property color hotInk: hotA.hslLightness > 0.4 && (0.3 * hotA.r + 0.59 * hotA.g + 0.11 * hotA.b) > 0.42 ? "#0c0c12" : "#ffffff"
    Item {       // общий ход: поворот пластинки, время фона. Идёт по player.tick; пластинка на виду крутится по кадрам экрана: по таймеру она дёргалась
        id: motion
        objectName: "motion"
        property real angle: 0
        property real speed: 0
        property real t: 0
        property real last: 0
        Connections {
            target: player.fresh ? player : null
            function onTick() {
                var n = Date.now(), dt = Math.max(0, Math.min((n - motion.last) / 1000, 0.1)), aim = player.paused || player.ended ? 0 : 1
                motion.last = n
                motion.speed += (aim - motion.speed) * (1 - Math.exp(-dt / 0.6))
                if (!aim && motion.speed < 0.004) motion.speed = 0
                if (motion.speed === 0) return
                if (!turner.running) motion.angle = (motion.angle + motion.speed * 60 * dt) % 360
                motion.t += motion.speed * dt
            }
        }
        FrameAnimation {       // через кадр, если экран быстрее 105 Гц: глазу хватает, видеокарте легче
            id: turner
            property real left: 0
            running: player.fresh && motion.speed > 0 && (zenView.discSeen || libView.discSeen)
            onTriggered: {
                left += Math.min(frameTime, 0.05)
                if (left < 0.0095) return
                motion.angle = (motion.angle + motion.speed * 60 * left) % 360
                left = 0
            }
        }
    }
    readonly property real barFull: mix(96, 150)
    // ничего не играет — панели внизу нет; с первой песней она выезжает снизу
    property real barShow: player.title !== "" ? 1 : 0
    Behavior on barShow { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
    readonly property int barH: Math.round(barFull * barShow)
    readonly property string fontName: player.face
    property bool queueOpen: false
    readonly property bool queueShown: queueOpen && player.title !== ""
    // широкое окно — очередь сдвигает содержимое, узкое — ложится поверх
    readonly property bool queueAside: width >= 1150
    readonly property real queueInset: queueAside ? queue.width * queue.show : 0        // едет вместе с панелью
    readonly property int queueTarget: queueAside && queueShown ? queue.width : 0       // каким станет

    function fmt(t) {
        if (!(t > 0)) return "0:00"
        var m = Math.floor(t / 60), s = Math.floor(t % 60)
        return m + ":" + (s < 10 ? "0" : "") + s
    }

    Item {     // всё видимое; слой нужен только для скругления углов
    id: page
    anchors.fill: parent
    layer.enabled: win.floating
    layer.effect: ShaderEffect {
        fragmentShader: "shaders/corners.frag.qsb"
        property var source
        property real radius: 15 * player.roundWin
        property size res: Qt.size(width, height)
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.darker(win.bg, 1.6) }
            GradientStop { position: 1; color: win.bg }
        }
    }

    // ---------- фон: размытая обложка (готовая картинка из backend.cover_backdrop) ----------
    Item {
        id: backdrop
        anchors.fill: parent
        opacity: win.zenPage && !player.fresh || player.backUrl === "" ? 0 : player.look.back       // у прежнего zen свой фон
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 260 } }
        property string shown: ""
        // новая обложка «заливает» окно снизу вверх поверх старой, потом сама становится нижним слоем
        function swap() {
            var url = player.backUrl
            if (url === shown) return
            if (flood.running) flood.stop()
            if (blend.running) blend.stop()
            backOld.source = shown
            shown = url
            if (url === "") return          // обложки нет — фон просто гаснет
            backNew.source = url
            if (player.fresh) blend.start()
            else if (win.zenPage) settle()
            else {
                newWave()
                flood.start()
            }
        }
        // форма волны: 8 случайных чисел; из 24 вариантов берётся самый непохожий на 12 последних
        property var lastWaves: []
        function newWave() {
            var best = null, bestD = -1
            for (var k = 0; k < 24; k++) {
                var c = []
                for (var i = 0; i < 8; i++) c.push(Math.random())
                var near = 99
                for (var j = 0; j < lastWaves.length; j++) {
                    var d = 0
                    for (i = 0; i < 8; i++) d += (c[i] - lastWaves[j][i]) * (c[i] - lastWaves[j][i])
                    near = Math.min(near, d)
                }
                if (near > bestD) { bestD = near; best = c }
            }
            lastWaves = lastWaves.concat([best]).slice(-12)
            pour.seed = Qt.vector4d(best[0], best[1], best[2], best[3])
            pour.seed2 = Qt.vector4d(best[4], best[5], best[6], best[7])
        }
        function settle() { backOld.source = shown; pour.level = 0; alive.k = 0 }
        Component.onCompleted: swap()
        Connections { target: player; function onCoverChanged() { backdrop.swap() } }
        Image { id: backOld; anchors.fill: parent; smooth: true; visible: !player.fresh }
        LiveBack {
            id: alive
            objectName: "alive"
            anchors.fill: parent
            visible: player.fresh
            was: backOld; now: backNew
            t: motion.t
            tile: player.fresh && !win.zenPage ? libView.hoverPic : ""
            dark: win.mix(1, 0.72)
            NumberAnimation { id: blend; target: alive; property: "k"; from: 0; to: 1; duration: 1300; easing.type: Easing.InOutSine; onFinished: backdrop.settle() }
        }
        Image { id: backNew; anchors.fill: parent; smooth: true; visible: false }
        ShaderEffect {
            id: pour
            objectName: "pour"
            anchors.fill: parent
            visible: flood.running
            fragmentShader: "shaders/flood.frag.qsb"
            property var src: backNew
            property real level: 0
            property real t: 0
            property real aspect: width / Math.max(height, 1)
            property color tint: win.accent
            property vector4d seed: Qt.vector4d(0, 0, 0, 0)
            property vector4d seed2: Qt.vector4d(0, 0, 0, 0)
        }
        ParallelAnimation {
            id: flood
            NumberAnimation { target: pour; property: "level"; from: 0; to: 1; duration: 1200; easing.type: Easing.InOutSine }
            NumberAnimation { target: pour; property: "t"; from: 0; to: 1.5; duration: 1200 }
            onFinished: backdrop.settle()
        }
    }

    // ---------- страницы ----------
    HelpBox { id: help; objectName: "helpBox"; parent: page; accent: win.accent; fontName: win.fontName; onClosed: libView.focusContent() }
    NameBox { id: nameBox; objectName: "nameBox"; parent: page; accent: win.accent; fontName: win.fontName }
    Connections { target: browser; function onNameAsked(h) { nameBox.ask(h) } }
    SongMenu { id: songMenu; objectName: "menu"; parent: page; accent: win.accent; fontName: win.fontName }
    LibraryView {
        menu: songMenu
        id: libView
        wholeW: win.width
        queueW: win.queueAside ? queue.width : 0
        anchors.fill: parent
        anchors.rightMargin: win.queueInset
        inset: win.queueInset
        insetTarget: win.queueTarget
        topInset: win.headH
        spin: visible ? motion.angle : 0        // скрытую страницу не крутить
        hot: win.hotA
        hotInk: win.hotInk
        barH: Math.round(96 * win.barShow)
        opacity: win.zenPage ? 0 : 1
        visible: opacity > 0
        scale: win.zenPage ? 0.97 : 1
        Behavior on opacity { NumberAnimation { duration: 260 } }
        Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        onKeyPressed: function (e) { win.handleKey(e) }
    }
    ZenView {     // выезжает снизу, как плеер в YouTube Music
        id: zenView
        rightInset: win.queueInset
        insetTarget: win.queueTarget
        topInset: win.headH
        width: parent.width
        height: parent.height
        barH: Math.round(((player.clip.on ? player.clip.isFull : player.view === "viz" && player.vizFull) ? 96 : 150) * win.barShow)   // своя, чтобы обложка не прыгала
        vizFull: win.vizFull
        spin: visible ? motion.angle : 0
        rowHost: bar
        y: win.zenPage ? 0 : parent.height * 0.35
        opacity: win.zenPage ? 1 : 0
        visible: opacity > 0
        Behavior on y { NumberAnimation { duration: 340; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: 280 } }
    }

    HoverHandler { enabled: win.zenPage; onPointChanged: if (hovered) zenView.stir(point.position); onHoveredChanged: if (!hovered) zenView.calm() }

    // ---------- очередь справа ----------
    QueuePanel {
        menu: songMenu
        id: queue
        objectName: "queuePanel"
        onGone: libView.searchField.text = ""
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.bottomMargin: win.barH
        x: parent.width - width * show
        property real show: win.queueShown ? 1 : 0
        Behavior on show { NumberAnimation { duration: 360; easing.type: Easing.InOutCubic } }
        visible: show > 0
        topInset: win.headH
        solid: win.zenPage || !win.queueAside
    }

    // ---------- низ: название, ритм, полоса, кнопки ----------
    Item {
        id: bar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: win.barH - win.barFull
        height: win.barFull
        visible: win.barShow > 0

        // клик по пустому месту панели — открыть/закрыть zen (как плеер в YouTube Music);
        // кнопки, полоса и громкость лежат выше и ловят клик сами
        MouseArea {
            anchors.fill: parent
            enabled: player.title !== ""
            cursorShape: Qt.PointingHandCursor
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onClicked: function (m) { if (m.button === Qt.RightButton) songMenu.openAt(this, m, "now", 0); else player.togglePage() }
        }
        Swipe {     // тачпад: вверх — открыть zen, вниз — закрыть, вбок — другая песня
            anchors.fill: parent
            enabled: player.title !== "" && !player.tap
            updown: true; far: 90
            onGoUp: if (!win.zenPage) player.setPage("zen")
            onGoDown: if (win.zenPage) player.setPage("library")
            onGoLeft: player.next()
            onGoRight: player.prev()
        }

        Rectangle {
            anchors.fill: parent
            visible: opacity > 0
            opacity: win.vizFull ? 0 : 1 - win.big
            color: Qt.rgba(0, 0, 0, player.fresh ? 0.30 : 0.35)
            Rectangle { visible: !player.fresh; width: parent.width; height: 1; color: Qt.alpha(win.accent, 0.28) }
        }
        Rectangle {   // «только визуализатор»: без плашки — мягкое полупрозрачное затемнение в цвет обложки, начинается выше панели
            id: vizShade
            visible: win.vizFull
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: parent.height + 90
            readonly property color shade: Qt.darker(win.accent, 3.2)
            gradient: Gradient {
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 0.45; color: Qt.alpha(vizShade.shade, 0.22) }
                GradientStop { position: 1.0; color: Qt.alpha(vizShade.shade, 0.6) }
            }
        }
        Rectangle {   // затемнение начинается выше панели и нарастает без излома: ровная полоса там, где оно началось, была видна
            id: zenShade
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: parent.height + 130
            visible: opacity > 0
            opacity: win.big
            readonly property real dark: player.view === "viz" ? 0.65 : 0.35
            gradient: Gradient {
                GradientStop { position: 0; color: "transparent" }
                GradientStop { position: 0.12; color: Qt.rgba(0, 0, 0, zenShade.dark * 0.04) }
                GradientStop { position: 0.25; color: Qt.rgba(0, 0, 0, zenShade.dark * 0.16) }
                GradientStop { position: 0.38; color: Qt.rgba(0, 0, 0, zenShade.dark * 0.37) }
                GradientStop { position: 0.5; color: Qt.rgba(0, 0, 0, zenShade.dark * 0.60) }
                GradientStop { position: 0.62; color: Qt.rgba(0, 0, 0, zenShade.dark * 0.81) }
                GradientStop { position: 0.74; color: Qt.rgba(0, 0, 0, zenShade.dark * 0.94) }
                GradientStop { position: 0.88; color: Qt.rgba(0, 0, 0, zenShade.dark) }
            }
        }

        // мини-обложка (в библиотеке): клик — в zen
        Rectangle {
            id: mini
            visible: opacity > 0 && player.title !== ""
            opacity: 1 - win.big
            scale: 1 - 0.25 * win.big
            x: 20 - 24 * win.big
            y: 14 + 6 * win.big
            width: 56; height: 56
            radius: 6 * player.roundCover
            color: Qt.darker(win.accent, 2.2)
            Image { id: miniImg; anchors.fill: parent; source: player.coverUrl; fillMode: Image.PreserveAspectCrop; sourceSize.width: 224; mipmap: true; visible: false; asynchronous: true; retainWhileLoading: true }
            ShaderEffect {      // mipmap — иначе тонкие линии на обложке рвутся в крошки; шейдер — скруглить углы
                anchors.fill: parent
                visible: miniImg.status === Image.Ready || miniImg.status === Image.Loading
                fragmentShader: "shaders/corners.frag.qsb"
                property var source: miniImg
                property real radius: mini.radius
                property size res: Qt.size(width, height)
            }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                onClicked: win.zenPage ? player.toggleVizFull() : player.setPage("zen") }
        }

        Column {
            anchors.left: parent.left
            anchors.leftMargin: player.title ? win.mix(92, 48) : 48
            anchors.right: controls.left
            anchors.rightMargin: 24
            y: win.mix(17, player.fresh ? 10 : 18)
            spacing: win.mix(2, player.fresh ? 3 : 4)
            Text { textFormat: Text.PlainText;     // размер меняется масштабом: шрифт по целым точкам дёргался бы
                transformOrigin: Item.TopLeft
                scale: player.title ? win.mix(17 / font.pixelSize, 1) : 14 / font.pixelSize
                width: Math.min(parent.width, zenView.rowRoom > 0 && win.zenPage ? Math.max(120, bar.width - 96 - zenView.rowRoom) : parent.width) / scale
                height: implicitHeight * scale
                text: player.title || (!browser.loaded ? "" : player.music === "files" ? qsTr("Выбери альбом — клик по обложке, ▶ — сразу играть") : qsTr("Нажми / и найди песню — за ней сами пойдут похожие"))
                color: player.title ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#8a8aa0")
                font.family: win.fontName
                font.pixelSize: player.fresh ? 32 : 26
                style: win.vizFull ? Text.Raised : Text.Normal; styleColor: "#c0000000"
                font.weight: player.title ? Font.Bold : Font.Normal
                elide: Text.ElideRight
                MouseArea { anchors.fill: parent; enabled: !win.bigBar && player.title !== ""
                    cursorShape: Qt.PointingHandCursor; onClicked: player.setPage("zen") }
            }
            Text { textFormat: Text.PlainText;   // конец альбома — понятно, что музыка кончилась, а не зависла
                width: parent.width
                visible: player.ended
                text: "■  " + player.endText + qsTr("  ·  ▶ — сыграть сначала")
                color: win.accent
                font.family: win.fontName
                font.pixelSize: win.bigBar ? 15 : 13
                style: win.vizFull ? Text.Raised : Text.Normal; styleColor: "#c0000000"
                font.weight: Font.DemiBold
                elide: Text.ElideRight
                opacity: visible ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 250 } }
            }
            Row {   // исполнитель · альбом · качество: первые два — ссылки на свои страницы
                id: whoRow
                transformOrigin: Item.TopLeft
                scale: win.mix(13 / 15, 1)
                width: parent.width / scale
                height: implicitHeight * scale
                visible: !player.ended || win.bigBar
                readonly property real room: width - (metaT.visible ? metaT.implicitWidth * win.big : 0)
                BarLink {
                    objectName: "artistLink"
                    text: player.artist
                    width: Math.min(implicitWidth, Math.max(whoRow.room * 0.45, whoRow.room - albumLink.implicitWidth - 24))
                    onClicked: { libView.searchField.text = ""; browser.act("now", 0, "artist"); player.setPage("library") }
                }
                BarText { visible: player.artist !== "" && player.album !== ""; text: "  ·  " }
                BarLink {
                    id: albumLink
                    objectName: "albumLink"
                    text: player.album
                    width: Math.min(implicitWidth, Math.max(0, whoRow.room - x))
                    onClicked: { libView.searchField.text = ""; browser.act("now", 0, "album"); player.setPage("library") }
                }
                BarText { id: metaT; visible: win.big > 0 && player.meta !== ""; opacity: win.big; text: "  ·  " + player.meta }
            }
            Row {   // ♩ 128 BPM · ля минор  ● ○ ○ ○
                id: beatRow
                // светлый оттенок обложки: читается и на тёмных обложках
                readonly property color tone: Qt.hsla(Math.max(0, win.accent.hslHue), Math.min(win.accent.hslSaturation, 0.75), 0.72, 1)
                spacing: 10
                opacity: Math.max(0, win.big * 2 - 1)
                visible: opacity > 0 && !player.ended && (player.bpm > 0 || player.keyName !== "")
                readonly property int k: ((Math.floor(zenView.beatX) % 4) + 4) % 4
                Text { textFormat: Text.PlainText; text: "♩"; color: zenView.beatOn ? beatRow.tone : Qt.darker(beatRow.tone, 1.8); font.pixelSize: 15; visible: player.bpm > 0 }
                Text { textFormat: Text.PlainText; text: Math.round(player.bpm) + " BPM"; color: "#e8e8f0"; font.pixelSize: 14; font.bold: true; visible: player.bpm > 0 }
                Text { textFormat: Text.PlainText; text: "·"; color: (player.fresh ? "#a4ffffff" : "#5a5a70"); font.pixelSize: 14; visible: player.bpm > 0 && player.keyName !== "" }
                Text { textFormat: Text.PlainText; text: player.keyName; color: beatRow.tone; font.pixelSize: 14; visible: player.keyName !== "" }
                Row {
                    spacing: 6
                    visible: player.bpm > 0
                    anchors.verticalCenter: parent.verticalCenter
                    Repeater {
                        model: 4
                        Rectangle {
                            required property int index
                            width: 8; height: 8; radius: 4 * player.round
                            readonly property bool lit: !player.paused && beatRow.k === index
                            color: lit ? (index === 0 ? beatRow.tone : "#e8e8f0") : "transparent"
                            border.color: lit ? color : Qt.alpha(beatRow.tone, 0.45)
                            border.width: 1.5
                        }
                    }
                }
            }
        }

        Text { textFormat: Text.PlainText;   // дальше ▸ …
            anchors.right: parent.right
            anchors.rightMargin: 48
            y: 22
            text: qsTr("дальше ▸ ") + player.upNext
            visible: win.bigBar && player.upNext !== ""
            opacity: zenView.rowRoom > 0 ? 0 : player.upNextLevel * win.big
            color: "#c8c8d8"
            font.family: win.fontName
            font.pixelSize: 15
            width: Math.min(implicitWidth, parent.width * 0.35)
            elide: Text.ElideRight
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: win.queueOpen = !win.queueOpen }
        }

        Row {
            id: controls
            anchors.right: parent.right
            anchors.rightMargin: 48
            y: win.mix(20, 58)
            spacing: 6
            Item {     // табы этой песни на Songsterr — если включены в «Настройках»
                objectName: "tabsBtn"
                width: 34; height: 34; anchors.verticalCenter: parent.verticalCenter
                visible: player.title !== "" && browser.tabsOn
                QIcon { anchors.centerIn: parent; kind: "guitar"
                    color: tbm.containsMouse ? "#ffffff" : "#c0c0d0"
                    scale: tbm.pressed ? 0.85 : tbm.containsMouse ? 1.12 : 1
                    Behavior on scale { NumberAnimation { duration: 120 } }
                    Behavior on color { ColorAnimation { duration: 200 } } }
                Text { textFormat: Text.PlainText;
                    anchors.horizontalCenter: parent.horizontalCenter; y: -12
                    text: qsTr("Табы  ↗")
                    color: "#ffffff"; font.family: win.fontName; font.pixelSize: 12; font.bold: true
                    opacity: tbm.containsMouse ? 1 : 0
                    visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: 150 } }
                }
                MouseArea { id: tbm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.act("now", 0, "tabs") }
            }
            Item {     // перемешать очередь; ещё раз — вернуть порядок
                objectName: "shuffleBtn"
                width: 34; height: 34; anchors.verticalCenter: parent.verticalCenter
                visible: player.title !== ""
                QIcon { anchors.centerIn: parent; kind: "shuffle"
                    color: player.shuffled ? Qt.lighter(win.accent, 1.5) : xm.containsMouse ? "#ffffff" : "#c0c0d0"
                    scale: xm.pressed ? 0.85 : xm.containsMouse ? 1.12 : 1
                    Behavior on scale { NumberAnimation { duration: 120 } }
                    Behavior on color { ColorAnimation { duration: 200 } } }
                Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: 30; width: 4; height: 4; radius: 2; color: Qt.lighter(win.accent, 1.5); visible: player.shuffled }
                MouseArea { id: xm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: player.toggleShuffle() }
            }
            Item {     // повтор: выключен → всё → одна песня
                objectName: "repeatBtn"
                width: 34; height: 34; anchors.verticalCenter: parent.verticalCenter
                visible: player.title !== ""
                QIcon { anchors.centerIn: parent; kind: "repeat"
                    color: player.repeatMode > 0 ? Qt.lighter(win.accent, 1.5) : rpm.containsMouse ? "#ffffff" : "#c0c0d0"
                    scale: rpm.pressed ? 0.85 : rpm.containsMouse ? 1.12 : 1
                    Behavior on scale { NumberAnimation { duration: 120 } }
                    Behavior on color { ColorAnimation { duration: 200 } } }
                Text { textFormat: Text.PlainText; visible: player.repeatMode === 2; anchors.centerIn: parent; text: "1"; color: Qt.lighter(win.accent, 1.5); font.pixelSize: 9; font.bold: true }
                Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: 30; width: 4; height: 4; radius: 2; color: Qt.lighter(win.accent, 1.5); visible: player.repeatMode > 0 }
                MouseArea { id: rpm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: player.cycleRepeat() }
            }
            TBtn { kind: "prev"; s: 20; onClicked: player.prev() }
            TBtn { kind: "play"; s: player.fresh ? 20 : 28; round: player.fresh; playing: player.title !== "" && !player.paused && !player.ended
                   onClicked: player.togglePause() }
            TBtn { kind: "next"; s: 20; onClicked: player.next() }
            Item { width: 10; height: 1 }
            Item {   // громкость: тянуть мышкой, клик или колёсико (MouseArea поверх полосок, не внутри Row — Row сдвигал её вбок)
                width: volBars.width; height: 24
                Text { textFormat: Text.PlainText;      // сколько процентов: под мышкой и пока меняется
                    objectName: "volText"
                    property bool live: false
                    readonly property int vol: Math.round(player.volume)
                    onVolChanged: if (live) volStay.restart()
                    Timer { interval: 2500; running: true; onTriggered: parent.live = true }
                    Timer { id: volStay; interval: 1400 }
                    anchors.horizontalCenter: parent.horizontalCenter; y: -15
                    text: vol + " %"
                    color: vol > 100 ? "#ffb35c" : "#ffffff"      // громче исходного — звук может хрипеть
                    font.family: win.fontName; font.pixelSize: 12; font.bold: true
                    opacity: volArea.containsMouse || volArea.pressed || volStay.running ? 1 : 0
                    visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: 150 } }
                }
                anchors.verticalCenter: parent.verticalCenter
                Row {
                    id: volBars
                    spacing: 3
                    anchors.verticalCenter: parent.verticalCenter
                    Repeater {
                        model: 10
                        Rectangle {
                            required property int index
                            width: 5
                            height: 6 + index * 1.6
                            radius: 1.5 * player.round
                            anchors.bottom: parent.bottom
                            color: Qt.tint("#3a3a4c", Qt.alpha(win.accent, Math.max(0, Math.min(1, player.volume / 10 - index))))   // последняя — частью
                        }
                    }
                }
                MouseArea {
                    id: volArea
                    objectName: "volArea"
                    hoverEnabled: true
                    anchors.fill: parent
                    anchors.margins: -8
                    cursorShape: Qt.PointingHandCursor
                    preventStealing: true
                    property real turned: 0          // тачпад шлёт крохи: шаг — когда набралось на щелчок колёсика
                    onWheel: function (w) {
                        if (turned * w.angleDelta.y < 0) turned = 0
                        turned += w.angleDelta.y
                        var k = Math.trunc(turned / 120); turned -= k * 120
                        if (k !== 0) player.setVolume(player.volume + 5 * k)
                    }
                    function aim(x) { player.setVolume(Math.round(Math.max(0, Math.min(1, (x - 8) / volBars.width)) * 100)) }
                    onPressed: function (m) { aim(m.x) }
                    onPositionChanged: function (m) { if (pressed) aim(m.x) }      // за край можно выйти: останется 0 или 100
                }
            }
            Item { width: 8; height: 1 }
            Item {          // лайк; только когда вошли в аккаунт
                objectName: "likeBtn"
                width: 30; height: 34; anchors.verticalCenter: parent.verticalCenter
                visible: browser.signed && player.title !== ""
                QIcon { anchors.centerIn: parent; kind: "up"; full: browser.liked
                    color: browser.liked ? Qt.lighter(win.accent, 1.5) : hm.containsMouse ? "#ffffff" : "#c0c0d0"
                    scale: hm.pressed ? 0.8 : hm.containsMouse ? 1.12 : 1
                    Behavior on scale { NumberAnimation { duration: 120 } }
                    Behavior on color { ColorAnimation { duration: 200 } } }
                MouseArea { id: hm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.toggleLike() }
            }
            Item {     // не нравится — и сразу следующая
                objectName: "hateBtn"
                width: 30; height: 34; anchors.verticalCenter: parent.verticalCenter
                visible: browser.signed && player.title !== ""
                QIcon { anchors.centerIn: parent; anchors.verticalCenterOffset: 1; kind: "down"; full: browser.disliked
                    color: browser.disliked ? Qt.lighter(win.accent, 1.5) : dm.containsMouse ? "#ffffff" : "#c0c0d0"
                    scale: dm.pressed ? 0.8 : dm.containsMouse ? 1.12 : 1
                    Behavior on scale { NumberAnimation { duration: 120 } }
                    Behavior on color { ColorAnimation { duration: 200 } } }
                MouseArea { id: dm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: browser.toggleDislike() }
            }
            Rectangle {     // очередь
                objectName: "queueBtn"
                width: 34; height: 34
                anchors.verticalCenter: parent.verticalCenter
                visible: player.title !== ""
                color: "transparent"
                QIcon { anchors.centerIn: parent; kind: "note"
                    color: win.queueOpen ? Qt.lighter(win.accent, 1.5) : qm.containsMouse ? "#ffffff" : "#c0c0d0"
                    scale: qm.pressed ? 0.85 : qm.containsMouse ? 1.12 : 1
                    Behavior on scale { NumberAnimation { duration: 120 } }
                    Behavior on color { ColorAnimation { duration: 200 } } }
                MouseArea { id: qm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: win.queueOpen = !win.queueOpen }
            }
        }

        // полоса прогресса
        Item {
            id: prog
            anchors.left: parent.left
            anchors.leftMargin: win.mix(92, 48)
            anchors.right: parent.right
            anchors.rightMargin: 48
            anchors.bottom: parent.bottom
            anchors.bottomMargin: win.mix(8, 22)
            height: 18
            visible: player.title !== ""
            readonly property real frac: player.duration > 0 ? Math.min(player.position / player.duration, 1) : 0
            Text { textFormat: Text.PlainText; id: tl; text: win.fmt(player.position); color: win.vizFull ? "#d0d0dc" : (player.fresh ? "#c4ffffff" : "#a0a0b4"); font.pixelSize: 13; style: win.vizFull ? Text.Raised : Text.Normal; styleColor: "#c0000000"; anchors.verticalCenter: parent.verticalCenter }
            Text { textFormat: Text.PlainText; id: tr; text: win.fmt(player.duration); color: win.vizFull ? "#d0d0dc" : (player.fresh ? "#c4ffffff" : "#a0a0b4"); font.pixelSize: 13; style: win.vizFull ? Text.Raised : Text.Normal; styleColor: "#c0000000"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter }
            Rectangle {
                id: track
                anchors.left: tl.right; anchors.leftMargin: 14
                anchors.right: tr.left; anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                height: pma.containsMouse ? 6 : 4
                radius: 3 * player.round
                color: Qt.alpha("#2e2e3e", 1 - wavy)
                readonly property bool hasWave: player.wave.length > 0 && player.look.strip === "wave"
                property real wavy: hasWave ? 1 : 0        // 0 — линия, 1 — волна; одно плавно превращается в другое
                Behavior on wavy { NumberAnimation { duration: 420; easing.type: Easing.InOutCubic } }
                Item {     // волна песни: тусклая целиком, сверху яркая — до текущего места
                    id: waveBox
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width
                    height: 26
                    visible: track.wavy > 0
                    opacity: Math.min(1, track.wavy * 2.5)
                    transform: Scale { origin.y: waveBox.height / 2; yScale: 0.1 + 0.9 * track.wavy }
                    WaveView { id: waveDim; anchors.fill: parent; peaks: player.wave; color: pma.containsMouse ? "#80ffffff" : "#55ffffff" }
                    Item {
                        width: parent.width * prog.frac
                        height: parent.height
                        clip: true
                        WaveView { width: waveBox.width; height: waveBox.height; peaks: player.wave; color: player.fresh ? win.hotA : Qt.lighter(win.accent, 1.35); color2: player.fresh ? win.hotB : "transparent" }
                    }
                    // Новый вид: за местом, где играет, тянется горячий хвост — столбики в нём приподнимаются в такт. Всё считается от
                    // дробного места (head), а не от номера столбика: иначе хвост перескакивал на целый столбик
                    property real live: player.fresh && !player.paused && track.hasWave ? 1 : 0
                    Behavior on live { NumberAnimation { duration: 300; easing.type: Easing.InOutSine } }
                    Repeater {
                        objectName: "tail"
                        model: waveBox.live > 0 ? 9 : 0
                        Rectangle {
                            required property int index
                            readonly property int n: waveDim.bars.length
                            readonly property real step: n > 0 ? waveBox.width / n : 5
                            readonly property real head: waveBox.width * prog.frac / step
                            readonly property int at: Math.floor(head) - index
                            readonly property real gone: head - at                    // сколько столбиков назад прошли его левый край
                            readonly property real t: Math.min(1, gone) * Math.max(0, Math.min(1, 1 - (gone - 1) / 7))
                            readonly property real near: t * t * (3 - 2 * t) * waveBox.live
                            readonly property real beat: player.bpm > 0 ? Math.pow(Math.abs(Math.cos(Math.PI * zenView.beatX)), 3) : 0.5 + 0.5 * Math.sin(player.position * 7)
                            visible: at >= 0 && at < n && near > 0.003 && width > 0
                            x: at * step + 1; width: Math.min(step - 2, gone * step - 1); radius: Math.min(1.2, width / 2)
                            height: visible ? Math.max(waveDim.bars[at] * waveBox.height, 2) + 8 * near * (0.3 + 0.7 * beat) : 0      // приподнимаются вместе, не вразнобой
                            y: (waveBox.height - height) / 2
                            color: Qt.tint(Qt.tint(win.hotA, Qt.alpha(win.hotB, Math.max(0, Math.min(1, (at + 0.5) / Math.max(1, n))))), Qt.alpha(win.hotB, Math.min(1, near * 1.6)))     // под хвостом — тот же перелив, что у самой волны
                        }
                    }
                }
                Rectangle {
                    visible: opacity > 0
                    opacity: 1 - track.wavy
                    width: parent.width * prog.frac
                    height: parent.height
                    radius: 3 * player.round
                    color: win.accent
                }
                Rectangle {
                    x: parent.width * prog.frac - width / 2
                    anchors.verticalCenter: parent.verticalCenter
                    width: 12; height: 12; radius: 6 * player.round
                    color: "#ffffff"
                    visible: pma.containsMouse && !track.hasWave
                }
                MouseArea {
                    id: pma
                    anchors.fill: parent
                    anchors.margins: -8     // ниже m.x - 8 — из-за этого поля
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onPressed: function (m) { player.seekTo((m.x - 8) / track.width * player.duration) }
                    onPositionChanged: function (m) { if (pressed) player.seekTo((m.x - 8) / track.width * player.duration) }
                }
                SideWheel {     // тачпад вбок по волне — мотать песню
                    id: scrub
                    anchors.fill: pma
                    hoverEnabled: true
                    property real want: -1
                    onMoved: function (d) {
                        if (want < 0) want = player.position
                        want = Math.max(0, Math.min(player.duration - 1, want + d / track.width * player.duration))
                        if (!scrubGo.running) scrubGo.start()
                        scrubEnd.restart()
                    }
                    Timer { id: scrubGo; interval: 60; onTriggered: if (scrub.want >= 0) player.seekTo(scrub.want) }
                    Timer { id: scrubEnd; interval: 300; onTriggered: scrub.want = -1 }
                }
            }
        }
    }

    Rectangle {      // взмах вбок: стрелка у края, ярче — сработало
        z: 4
        readonly property bool toRight: win.pull > 0
        property bool wasRight: true
        onToRightChanged: if (win.pull !== 0) wasRight = toRight
        width: 52; height: 52; radius: 26
        x: wasRight ? -52 + 76 * opacity : parent.width - win.queueInset - 24 * opacity - 52 * opacity
        y: (parent.height - win.barH - height) / 2
        color: Math.abs(win.pull) >= 1 ? win.accent : "#e0202030"
        border.color: "#40ffffff"
        opacity: Math.min(1, Math.abs(win.pull) * 1.2)
        visible: opacity > 0.05
        Behavior on opacity { NumberAnimation { duration: 120 } }
        Text { textFormat: Text.PlainText; anchors.centerIn: parent; anchors.verticalCenterOffset: -3; text: parent.wasRight ? "‹" : "›"; color: "#ffffff"; font.family: win.fontName; font.pixelSize: 34 }
    }

    // ---------- всплывающая подпись ----------
    Text { textFormat: Text.PlainText;
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        // в библиотеке — над нижней панелью (сверху мешает названию альбома), в zen — сверху
        y: win.zenPage ? 28 + win.headH : win.height - win.barH - 56
        z: 3
        width: Math.min(implicitWidth, parent.width - 80)
        elide: Text.ElideRight
        Rectangle { z: -1; anchors.fill: parent; anchors.margins: -10; anchors.leftMargin: -18; anchors.rightMargin: -18
            radius: (height / 2) * player.roundWin; color: "#d8101018"; visible: toast.text !== "" }
        text: player.toast || player.status
        color: "#e0e0ee"
        font.family: win.fontName
        font.pixelSize: 16
        opacity: 0
        Connections {
            target: player
            function onStatusChanged() { toast.opacity = 1; toastFade.restart() }
        }
        SequentialAnimation {
            id: toastFade
            PauseAnimation { duration: 1400 }
            NumberAnimation { target: toast; property: "opacity"; to: 0; duration: 500 }
        }
    }

    // ---------- шапка окна ----------
    Item {
        id: header
        objectName: "header"
        width: parent.width
        height: win.headH
        visible: !win.fullScr
        opacity: win.active ? 1 : 0.6
        Behavior on opacity { NumberAnimation { duration: 150 } }
        function toggleMax() { if (win.visibility === Window.Maximized) win.showNormal(); else win.showMaximized() }

        MouseArea {     // потянуть — двигать окно, двойной клик — развернуть
            anchors.fill: parent
            property point from
            property bool moved: false
            onPressed: function (m) { from = Qt.point(m.x, m.y); moved = false }
            onPositionChanged: function (m) {
                if (!moved && Math.abs(m.x - from.x) + Math.abs(m.y - from.y) > 6) { moved = true; win.startSystemMove() }
            }
            onDoubleClicked: header.toggleMax()
        }
        Text { textFormat: Text.PlainText;
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.width - 280)
            text: win.title
            visible: !player.fresh          // в новом виде название и так внизу
            color: "#e8e8f0"
            font.family: win.fontName
            font.pixelSize: 14
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
        Row {
            anchors.right: parent.right
            anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12
            WBtn { kind: "help"; objectName: "helpBtn"; onClicked: help.open() }
            WBtn { kind: "min"; onClicked: win.showMinimized() }
            WBtn { kind: "max"; onClicked: header.toggleMax() }
            WBtn { kind: "close"; onClicked: win.close() }
        }
    }
    }     // page

    AutoScroll { objectName: "autoScroll"; anchors.fill: parent; z: 100 }

    // края окна — менять размер мышью
    component Grip: MouseArea {
        property int edges
        enabled: win.floating
        visible: enabled
        onPressed: win.startSystemResize(edges)
    }
    Grip { edges: Qt.LeftEdge; width: 4; height: parent.height; cursorShape: Qt.SizeHorCursor }
    Grip { edges: Qt.RightEdge; width: 4; height: parent.height; anchors.right: parent.right; cursorShape: Qt.SizeHorCursor }
    Grip { edges: Qt.TopEdge; width: parent.width; height: 4; cursorShape: Qt.SizeVerCursor }
    Grip { edges: Qt.BottomEdge; width: parent.width; height: 4; anchors.bottom: parent.bottom; cursorShape: Qt.SizeVerCursor }
    Grip { edges: Qt.TopEdge | Qt.LeftEdge; width: 12; height: 12; cursorShape: Qt.SizeFDiagCursor }
    Grip { edges: Qt.TopEdge | Qt.RightEdge; width: 12; height: 12; anchors.right: parent.right; cursorShape: Qt.SizeBDiagCursor }
    Grip { edges: Qt.BottomEdge | Qt.LeftEdge; width: 12; height: 12; anchors.bottom: parent.bottom; cursorShape: Qt.SizeBDiagCursor }
    Grip { edges: Qt.BottomEdge | Qt.RightEdge; width: 12; height: 12; anchors.right: parent.right; anchors.bottom: parent.bottom; cursorShape: Qt.SizeFDiagCursor }

    component WBtn: Rectangle {     // кнопки окна: кружок и значок, как в GNOME
        id: wb
        property string kind
        signal clicked
        width: 24; height: 24; radius: 12 * player.roundBtn
        color: wm.pressed ? "#50ffffff" : wm.containsMouse ? "#34ffffff" : "#1effffff"
        Text { textFormat: Text.PlainText; visible: wb.kind === "help"; anchors.centerIn: parent; text: "?"; color: "#ffffff"; font.family: win.fontName; font.pixelSize: 14; font.bold: true }
        Rectangle { visible: wb.kind === "min"; x: 8; y: 14; width: 8; height: 2; color: "#ffffff" }
        Rectangle { visible: wb.kind === "max"; x: 8; y: 8; width: 8; height: 8; color: "transparent"; border.color: "#ffffff"; border.width: 2 }
        Rectangle { visible: wb.kind === "close"; anchors.centerIn: parent; width: 11; height: 2; rotation: 45; antialiasing: true; color: "#ffffff" }
        Rectangle { visible: wb.kind === "close"; anchors.centerIn: parent; width: 11; height: 2; rotation: -45; antialiasing: true; color: "#ffffff" }
        MouseArea { id: wm; anchors.fill: parent; anchors.margins: -5; hoverEnabled: true; onClicked: wb.clicked() }
    }

    // ---------- клавиши (и в русской раскладке) ----------
    Shortcut {
        sequences: ["/", "Ctrl+F"]
        enabled: !libView.searchField.activeFocus
        onActivated: { player.setPage("library"); libView.searchField.forceActiveFocus(); libView.searchField.selectAll() }
    }
    Shortcut {
        sequences: ["F5", "Ctrl+R"]
        enabled: !win.zenPage
        onActivated: browser.refresh()
    }
    Shortcut {
        sequence: "F1"
        onActivated: help.open()
    }
    Shortcut {
        sequence: "F11"
        onActivated: win.visibility = win.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen
    }

    Item {     // клавиши в zen (в библиотеке их ловят сетка и список)
        id: keys
        focus: true
        Keys.onPressed: function (e) { win.handleKey(e) }
    }
    Component.onCompleted: libView.focusContent()
    Connections {
        target: player
        function onPageChanged() { if (win.zenPage) keys.forceActiveFocus(); else libView.focusContent() }
    }
    Connections {
        target: browser
        function onViewChanged() { if (!win.zenPage && !libView.searchField.activeFocus) libView.focusContent() }
    }

    function handleKey(e) {
        e.accepted = false
        var t = e.text.toLowerCase()
        var big = e.modifiers & Qt.ShiftModifier
        if (e.modifiers & Qt.ControlModifier) return
        if (player.tap) {       // разметка руками: остальные клавиши не мешают
            if (e.isAutoRepeat) { }
            else if (e.key === Qt.Key_Space || e.key === Qt.Key_Down) player.tapHit()
            else if (e.key === Qt.Key_Backspace) player.tapUndo()
            else if (e.key === Qt.Key_Escape) player.tapCancel()
            else if (t && "pз".indexOf(t) >= 0) player.togglePause()
            e.accepted = true
            return
        }
        // за клипом не видно ни диска с коробкой, ни (на всё окно) фона, волны и слов — их клавиши молчат, а не меняют всё втихую
        if (win.zenPage && t && (player.clip.on && "rк".indexOf(t) >= 0 || player.clip.isFull && "iшvмfаkлtе".indexOf(t) >= 0)) { e.accepted = true; return }
        if (t === "?") help.open()
        else if (e.key === Qt.Key_Space) player.togglePause()
        else if (e.key === Qt.Key_Escape || e.key === Qt.Key_Backspace) {
            if (win.zenPage) player.setPage("library")
            else if (!browser.back()) return
        }
        else if (win.zenPage && e.key === Qt.Key_Left) player.seek(big ? -30 : -5)
        else if (win.zenPage && e.key === Qt.Key_Right) player.seek(big ? 30 : 5)
        else if (win.zenPage && e.key === Qt.Key_Up) player.setVolume(player.volume + 5)
        else if (win.zenPage && e.key === Qt.Key_Down) player.setVolume(player.volume - 5)
        else if (t && "zя".indexOf(t) >= 0) player.togglePage()
        else if (t && "nт".indexOf(t) >= 0) player.next()
        else if (t && "eу".indexOf(t) >= 0) win.queueOpen = !win.queueOpen
        else if (t && "pзbи".indexOf(t) >= 0) player.prev()
        else if (t && "iш".indexOf(t) >= 0) player.cycleView()
        else if (t && "fа".indexOf(t) >= 0) player.toggleScene()
        else if (win.zenPage && t && "kл".indexOf(t) >= 0) player.toggleLetters()
        else if (win.zenPage && t && "tе".indexOf(t) >= 0) { if (big) player.tapForget(); else player.tapStart() }
        else if (win.zenPage && player.view === "viz" && t && "vм".indexOf(t) >= 0) player.vizStep(big ? -1 : 1)
        else if (win.zenPage && player.view === "wave" && t && "rк".indexOf(t) >= 0) player.toggleSpin()
        else if (win.zenPage && !player.vizFull && t && "rк".indexOf(t) >= 0) player.setDiscZen(!player.discZen)
        else if (win.zenPage && player.view === "wave" && t && "vм".indexOf(t) >= 0) player.waveStep(big ? -1 : 1)
        else if (win.zenPage && player.clip.on && (e.key === Qt.Key_Tab || (t && "hр".indexOf(t) >= 0))) player.clip.toggleFull()
        else if (win.zenPage && player.view === "viz" && (e.key === Qt.Key_Tab || (t && "hр".indexOf(t) >= 0))) player.toggleVizFull()
        else if (t && "cс".indexOf(t) >= 0) { player.setPage("library"); browser.showCurrent() }
        else if (t && "sыі".indexOf(t) >= 0) { if (win.zenPage) browser.shuffleAll(); else browser.shuffle() }   // в zen не видно, что открыто в библиотеке
        else if (t && "oщ".indexOf(t) >= 0) browser.reveal(win.zenPage ? -1 : libView.hoverRow)   // файл песни в «Файлах»
        else if (t && "]ъї".indexOf(t) >= 0) player.shiftLyrics(0.25)
        else if (t && "[х".indexOf(t) >= 0) player.shiftLyrics(-0.25)
        else if (t && "+=".indexOf(t) >= 0) player.setVolume(player.volume + 5)
        else if (t === "-") player.setVolume(player.volume - 5)
        else if (t && "qй".indexOf(t) >= 0) Qt.quit()
        else return
        e.accepted = true
    }

    component BarText: Text { textFormat: Text.PlainText;
        color: win.vizFull ? "#e4e4ee" : (player.fresh ? "#c4ffffff" : "#b0b0c4")
        font.family: win.fontName
        font.pixelSize: 15
        style: win.vizFull ? Text.Raised : Text.Normal; styleColor: "#c0000000"
        elide: Text.ElideRight
    }
    component BarLink: BarText {     // при наведении светлеет и подчёркивается
        id: link
        signal clicked
        visible: text !== ""
        font.underline: lm.containsMouse
        color: lm.containsMouse ? "#ffffff" : win.vizFull ? "#e4e4ee" : (player.fresh ? "#c4ffffff" : "#b0b0c4")
        MouseArea { id: lm; anchors.fill: parent; anchors.topMargin: -3; anchors.bottomMargin: -3
            hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: link.clicked() }
    }

    // кнопка панели: значок нарисован фигурами (у символов ▶ и ⏸ разная ширина — панель прыгала),
    // размер постоянный; наведение — чуть больше, нажатие — «вдавливается» и пружинит, круг-волна;
    // ▶ ⇄ ⏸ поворачиваются друг в друга, ⏮ ⏭ дёргаются в свою сторону
    component TBtn: Item {
        id: b
        property string kind: "play"
        property bool playing: false
        property bool round: false       // новый вид: цветной круг, значок тёмный
        property real s: 22
        signal clicked
        width: s + (round ? 26 : 18)
        height: width
        anchors.verticalCenter: parent ? parent.verticalCenter : undefined
        property color col: round ? win.hotInk : ma.containsMouse ? "#ffffff" : "#c0c0d0"
        Behavior on col { ColorAnimation { duration: 150 } }
        Rectangle { visible: b.round; anchors.centerIn: parent; width: parent.width; height: width; radius: width / 2 * player.roundBtn
            color: ma.containsMouse ? Qt.lighter(win.hotA, 1.12) : win.hotA
            scale: ma.pressed ? 0.93 : ma.containsMouse ? 1.05 : 1; Behavior on scale { SpringAnimation { spring: 5; damping: 0.28; epsilon: 0.005 } } }

        Rectangle {   // волна от нажатия
            id: ripple
            anchors.centerIn: parent
            width: 0; height: width; radius: width / 2
            color: win.accent
            opacity: 0
        }
        ParallelAnimation {
            id: rippleAnim
            NumberAnimation { target: ripple; property: "width"; from: b.s * 0.6; to: b.s * 2.1; duration: 380; easing.type: Easing.OutCubic }
            NumberAnimation { target: ripple; property: "opacity"; from: 0.35; to: 0; duration: 380; easing.type: Easing.OutCubic }
        }

        Item {
            id: ic
            anchors.centerIn: parent
            width: b.s; height: b.s
            scale: ma.pressed ? 0.8 : (ma.containsMouse ? 1.12 : 1)
            Behavior on scale { SpringAnimation { spring: 5; damping: 0.28; epsilon: 0.005 } }
            transform: Translate { id: nudge }

            // ▶
            Shape {
                anchors.fill: parent
                visible: b.kind === "play"
                preferredRendererType: Shape.CurveRenderer
                opacity: b.playing ? 0 : 1
                scale: b.playing ? 0.5 : 1
                rotation: b.playing ? -90 : 0
                Behavior on opacity { NumberAnimation { duration: 180 } }
                Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutBack } }
                Behavior on rotation { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                ShapePath {
                    strokeColor: b.col; strokeWidth: b.s * 0.08; joinStyle: ShapePath.RoundJoin
                    fillColor: b.col
                    startX: b.s * 0.2; startY: b.s * 0.08
                    PathLine { x: b.s * 0.94; y: b.s * 0.5 }
                    PathLine { x: b.s * 0.2; y: b.s * 0.92 }
                    PathLine { x: b.s * 0.2; y: b.s * 0.08 }
                }
            }
            // ⏸
            Item {
                anchors.fill: parent
                visible: b.kind === "play"
                opacity: b.playing ? 1 : 0
                scale: b.playing ? 1 : 0.5
                rotation: b.playing ? 0 : 90
                Behavior on opacity { NumberAnimation { duration: 180 } }
                Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutBack } }
                Behavior on rotation { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                Rectangle { x: b.s * 0.16; y: b.s * 0.08; width: b.s * 0.24; height: b.s * 0.84; radius: b.s * 0.06; color: b.col }
                Rectangle { x: b.s * 0.6; y: b.s * 0.08; width: b.s * 0.24; height: b.s * 0.84; radius: b.s * 0.06; color: b.col }
            }
            // ⏮ / ⏭ (⏭ — то же, отражённое)
            Item {
                anchors.fill: parent
                visible: b.kind !== "play"
                transform: Scale { origin.x: b.s / 2; xScale: b.kind === "next" ? -1 : 1 }
                Rectangle { x: b.s * 0.08; y: b.s * 0.12; width: b.s * 0.15; height: b.s * 0.76; radius: b.s * 0.05; color: b.col }
                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: b.col; strokeWidth: b.s * 0.08; joinStyle: ShapePath.RoundJoin
                        fillColor: b.col
                        startX: b.s * 0.92; startY: b.s * 0.14
                        PathLine { x: b.s * 0.3; y: b.s * 0.5 }
                        PathLine { x: b.s * 0.92; y: b.s * 0.86 }
                        PathLine { x: b.s * 0.92; y: b.s * 0.14 }
                    }
                }
            }
        }
        SequentialAnimation {
            id: nudgeAnim
            NumberAnimation { target: nudge; property: "x"; to: (b.kind === "next" ? 1 : -1) * b.s * 0.3; duration: 90; easing.type: Easing.OutQuad }
            NumberAnimation { target: nudge; property: "x"; to: 0; duration: 260; easing.type: Easing.OutBack }
        }
        MouseArea {
            id: ma
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                rippleAnim.restart()
                if (b.kind !== "play") nudgeAnim.restart()
                b.clicked()
            }
        }
    }
}
