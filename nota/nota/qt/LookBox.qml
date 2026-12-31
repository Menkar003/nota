import QtQuick
import QtQuick.Effects
import QtQuick.Controls.Basic

// «Настройки»: страница поверх песен. Слева настройки (каждый выбор нарисован), справа пример; всё меняется сразу.
FocusScope {
    id: box
    property color accent
    property string fontName
    property var samples: []                         // обложки для примера
    property var before: ({})                        // каким вид был, когда открыли
    property bool shown: false
    readonly property var look: player.look
    property bool parts: false                       // раскрыто «По частям»
    readonly property bool custom: look.cor_cover >= 0 || look.cor_btn >= 0 || look.cor_card >= 0 || look.cor_win >= 0
    property bool effects: false                     // поверх открыт выбор эффектов визуализатора
    signal closed
    signal keyPressed(var e)
    function open() { before = player.look; parts = custom; samples = browser.samples(); browser.askLinks(); player.loadIcons(); player.shared.count(); shown = true; pull(); flick.contentY = 0; forceActiveFocus() }
    function close() { if (!shown) return; shown = false; effects = false; closed() }
    visible: opacity > 0
    enabled: shown
    opacity: shown ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: 180 } }
    Keys.onPressed: function (e) {
        if (e.key === Qt.Key_Escape || e.key === Qt.Key_Backspace) { if (box.effects) box.effects = false; else box.close(); e.accepted = true }
        else box.keyPressed(e)
    }

    // ---------- выбор цвета ----------
    property string part: "accent"                   // что красим: accent / bg / sung
    readonly property bool own: look[part] !== ""
    readonly property color hot: Qt.hsla(accent.hslHue, Math.max(accent.hslSaturation, 0.65), 0.64, 1)
    readonly property color sung: look.sung !== "" ? look.sung : hot
    readonly property color now: part === "accent" ? player.accent : part === "bg" ? player.bg : sung
    // пределы яркости: на светлом фоне не прочесть белый текст, на тёмном цвете — подписи кнопок
    readonly property real lo: part === "bg" ? 0.03 : 0.42
    readonly property real hi: part === "accent" ? 0.80 : part === "bg" ? 0.24 : 0.92
    property real h: 0.5
    property real s: 0.5
    property real l: 0.5
    function pull() {
        if (now.hslHue >= 0) h = now.hslHue
        s = now.hslSaturation
        l = Math.max(lo, Math.min(hi, now.hslLightness))
    }
    function put() { player.setLook(part, Qt.hsla(h, s, l, 1).toString()) }
    function typed(t) {
        t = t.trim().replace(/^#?/, "#")
        if (!/^#[0-9a-fA-F]{6}$/.test(t)) return false
        var c = Qt.color(t)
        if (c.hslHue >= 0) h = c.hslHue
        s = c.hslSaturation; l = Math.max(lo, Math.min(hi, c.hslLightness))
        put()
        return true
    }
    function many(m) { player.setLooks(m); pull() }
    onPartChanged: pull()

    readonly property var themes: [
        { name: qsTr("Как у обложки"), accent: "", bg: "", sung: "", corner: 1, font: "Noto Sans", words: "Inter" },
        { name: qsTr("Ночь"), accent: "#7c8cff", bg: "#0b0d1c", sung: "#aab4ff", corner: 1, font: "Inter", words: "Inter" },
        { name: qsTr("Закат"), accent: "#ff8a5c", bg: "#25101c", sung: "#ffc078", corner: 1.6, font: "Nunito", words: "Nunito" },
        { name: qsTr("Лес"), accent: "#6fbf73", bg: "#0e1a12", sung: "#c5e8a0", corner: 1, font: "Montserrat", words: "Montserrat" },
        { name: qsTr("Розовая"), accent: "#ff6fae", bg: "#231020", sung: "#ffb3d9", corner: 2, font: "Comfortaa", words: "Comfortaa" },
        { name: qsTr("Терминал"), accent: "#35d06a", bg: "#07100a", sung: "#7dff9e", corner: 0, font: "JetBrains Mono", words: "JetBrains Mono" },
        { name: qsTr("Книга"), accent: "#d8a860", bg: "#1c150e", sung: "#f2d59b", corner: 0.4, font: "PT Serif", words: "Playfair Display" },
        { name: qsTr("Чёрная"), accent: "#c9c9d2", bg: "#080808", sung: "#ffffff", corner: 0, font: "Inter", words: "Oswald" }
    ]
    function isTheme(t) {
        if (custom) return false                     // тема вернула бы части к общей — значит, вид уже не она
        for (var k in t) if (k !== "name" && look[k] !== t[k] && !((k === "font" || k === "words") && player.fonts.indexOf(t[k]) < 0)) return false
        return true
    }
    function seven(f) { var o = []; for (var i = 0; i < 7; i++) o.push(f(i / 6)); return o }

    // ---------- детали ----------
    component Label: Text { textFormat: Text.PlainText; color: "#ececf4"; font.family: box.fontName; font.pixelSize: 14; elide: Text.ElideRight }
    component Note: Label { color: (player.fresh ? "#c4ffffff" : "#9a9aac"); font.pixelSize: 13 }
    component Title: Label { width: parent ? parent.width : implicitWidth; wrapMode: Text.Wrap; font.pixelSize: 17; font.bold: true; topPadding: 16 }
    component Card: Rectangle {                      // выбор, внутри нарисован пример
        id: card
        property bool on
        property string label
        default property alias art: artBox.data
        signal clicked
        radius: 10 * player.roundCard
        color: on ? Qt.alpha(box.accent, 0.28) : cm.containsMouse ? "#20ffffff" : "#10ffffff"
        border.width: on ? 2 : 1
        border.color: on ? box.accent : "#18ffffff"
        Item { id: artBox; anchors.fill: parent; anchors.margins: 10; anchors.bottomMargin: card.label ? 32 : 10 }
        Label { visible: text !== ""; text: card.label; font.pixelSize: 13; width: parent.width - 12; horizontalAlignment: Text.AlignHCenter
            anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 8 }
        MouseArea { id: cm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: card.clicked() }
    }
    component Btn: Rectangle {
        id: btn
        property string label
        signal clicked
        width: bl.implicitWidth + 28; height: 36; radius: 18 * player.roundBtn
        color: bm.containsMouse ? "#30ffffff" : "#18ffffff"
        opacity: enabled ? 1 : 0.4
        Label { id: bl; anchors.centerIn: parent; text: btn.label; font.weight: Font.DemiBold }
        MouseArea { id: bm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: btn.clicked() }
    }
    component Switch: Item {                         // да / нет
        id: sw
        property bool on
        property string label
        signal clicked
        width: parent.width; height: Math.max(36, swl.implicitHeight + 8)
        Label { id: swl; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 60; wrapMode: Text.Wrap; text: sw.label; font.weight: Font.DemiBold }
        Rectangle {
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            width: 44; height: 24; radius: 12
            color: sw.on ? box.accent : swm.containsMouse ? "#38ffffff" : "#24ffffff"
            Behavior on color { ColorAnimation { duration: 140 } }
            Rectangle { y: 3; x: sw.on ? 23 : 3; width: 18; height: 18; radius: 9; color: "#ffffff"; Behavior on x { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } } }
        }
        MouseArea { id: swm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: sw.clicked() }
    }
    component Slide: Item {
        id: sl
        property real value                          // 0..1
        property var stops: box.seven(function (x) { return Qt.alpha(box.accent, 0.15 + 0.85 * x) })
        signal moved(real v)
        width: parent ? parent.width : 0; height: 26
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width; height: 14; radius: 7 * player.round
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: sl.stops[0] }
                GradientStop { position: 0.1667; color: sl.stops[1] }
                GradientStop { position: 0.3333; color: sl.stops[2] }
                GradientStop { position: 0.5; color: sl.stops[3] }
                GradientStop { position: 0.6667; color: sl.stops[4] }
                GradientStop { position: 0.8333; color: sl.stops[5] }
                GradientStop { position: 1.0; color: sl.stops[6] }
            }
        }
        Rectangle {
            x: Math.max(0, Math.min(1, sl.value)) * (sl.width - width); anchors.verticalCenter: parent.verticalCenter
            width: 12; height: 24; radius: 6 * player.round; color: "#ffffff"
        }
        MouseArea {
            anchors.fill: parent; cursorShape: Qt.PointingHandCursor; preventStealing: true
            function go(x) { sl.moved(Math.max(0, Math.min(1, (x - 6) / (sl.width - 12)))) }
            onPressed: (m) => go(m.x)
            onPositionChanged: (m) => go(m.x)
        }
    }
    component Bars: Row {                            // кусочек волны песни
        id: bars
        property color tint: box.accent
        property int n: Math.max(0, Math.floor(width / 5))
        spacing: 2
        Repeater {
            model: bars.n
            Rectangle { required property int index
                anchors.verticalCenter: parent.verticalCenter
                width: 3; radius: 1.5 * player.round
                height: bars.height * (0.25 + 0.75 * Math.abs(Math.sin(index * 1.7) * Math.cos(index * 0.45)))
                color: index < bars.n * 0.4 ? bars.tint : "#55ffffff" }
        }
    }
    component Pic: Rectangle {                       // мини-обложка
        id: pic
        property int n: 0
        clip: true
        color: Qt.hsla((n * 0.23 + 0.55) % 1, 0.35, 0.34, 1)
        Label { anchors.centerIn: parent; visible: im.status !== Image.Ready; text: "♪"; color: "#90ffffff"; font.pixelSize: Math.max(8, pic.width * 0.4) }
        Image { id: im; anchors.fill: parent; asynchronous: true; fillMode: Image.PreserveAspectCrop; smooth: true; mipmap: true
            source: box.samples.length ? box.samples[pic.n % box.samples.length].pic : ""
            layer.enabled: pic.radius > 0; layer.effect: ShaderEffect {
                fragmentShader: "shaders/corners.frag.qsb"
                property var source
                property real radius: pic.radius
                property size res: Qt.size(width, height)
            } }
    }

    // ---------- сама страница ----------
    Rectangle { anchors.fill: parent; color: player.fresh && !player.ownBg ? Qt.hsla(Math.max(0, box.accent.hslHue), Math.min(box.accent.hslSaturation, 0.32), 0.115, 1) : Qt.tint(Qt.rgba(player.bg.r, player.bg.g, player.bg.b, 1), "#0affffff") }
    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = true; onPressed: box.forceActiveFocus() }

    Item {
        id: top
        x: 28; y: 10; width: parent.width - 56; height: 44
        Label { text: qsTr("Настройки"); font.pixelSize: 24; font.bold: true; anchors.verticalCenter: parent.verticalCenter; width: Math.max(0, parent.width - topBtns.width - 12); elide: Text.ElideRight }
        Row {
            id: topBtns
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            Btn { label: qsTr("Вернуть как было"); visible: enabled || box.width > 620; enabled: JSON.stringify(box.look) !== JSON.stringify(box.before); onClicked: box.many(box.before) }
            Btn { label: qsTr("Сбросить всё"); onClicked: { player.resetLook(); box.pull() } }
            Btn { label: qsTr("Готово"); onClicked: box.close() }
        }
    }

    readonly property bool wide: width > 760
    Flickable {
        id: flick
        objectName: "lookFlick"
        x: 28; anchors.top: top.bottom; anchors.topMargin: 6; anchors.bottom: parent.bottom
        width: (box.wide ? box.width - demo.width - 42 : box.width - 28) - 28
        contentHeight: col.height + 40
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: flick.contentHeight > flick.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        Column {
            id: col
            width: flick.width - 16
            spacing: 10
            readonly property real third: (width - 20) / 3
            readonly property real quarter: (width - 30) / 4

            Title { text: qsTr("Вид ноты"); topPadding: 0 }
            Switch { objectName: "freshSwitch"; label: qsTr("Новый вид"); on: player.fresh; onClicked: player.setLook("skin", player.fresh ? "old" : "new") }
            Note { width: parent.width; wrapMode: Text.Wrap; text: player.fresh ? qsTr("Фон живой, из конвертов выезжают диски. Выключишь — нота станет как раньше.") : qsTr("Сейчас прежний вид. Включишь — фон оживёт, а из обложек будут выезжать диски.") }
            Row {
                spacing: 10; visible: player.fresh
                Repeater {
                    model: [[qsTr("Пластинка"), "vinyl"], [qsTr("CD"), "cd"]]
                    Card {
                        id: mc
                        required property var modelData
                        objectName: "media-" + modelData[1]
                        width: (col.width - 10) / 2; height: 122
                        label: modelData[0]
                        on: box.look.media === modelData[1]
                        onClicked: player.setLook("media", modelData[1])
                        Item {
                            anchors.centerIn: parent; width: 122; height: 78
                            Image { id: mim; visible: false; source: box.samples.length ? box.samples[0].pic : ""; sourceSize.width: 256; mipmap: true }
                            ShaderEffect {
                                width: 76 * pad; height: width; x: 78 - width / 2; y: 39 - height / 2
                                fragmentShader: mc.modelData[1] === "vinyl" ? "shaders/vinyl.frag.qsb" : "shaders/disc.frag.qsb"
                                property Image art: mim
                                property real angle: 0.5
                                property real speed: 0
                                property real px: 1 / 76
                                property real pad: 1.18
                                property real has: mim.status === Image.Ready ? 1 : 0
                                property real aspect: mim.implicitHeight > 0 ? mim.implicitWidth / mim.implicitHeight : 1
                                property color tint: box.accent
                            }
                            Pic { n: 0; width: 78; height: 78; radius: 5 * player.roundCover }
                        }
                    }
                }
            }

            Title { text: qsTr("Готовые") }
            Grid {
                columns: 4; spacing: 10
                Repeater {
                    model: box.themes
                    Card {
                        id: th
                        required property var modelData
                        readonly property color a: modelData.accent || (player.look.accent ? "#8a8aa0" : player.accent)
                        width: col.quarter; height: 100
                        label: modelData.name
                        on: box.isTheme(modelData)
                        onClicked: { var m = Object.assign({}, modelData); delete m.name; box.many(m) }
                        Rectangle {
                            anchors.fill: parent; radius: 8 * th.modelData.corner; color: th.modelData.bg || "#14141e"; border.color: "#20ffffff"
                            Rectangle { x: 8; y: 8; width: 24; height: 24; radius: 6 * th.modelData.corner; color: th.a }
                            Text { textFormat: Text.PlainText; x: 40; y: 8; height: 24; verticalAlignment: Text.AlignVCenter; text: qsTr("Аа"); color: th.modelData.sung || th.a; font.family: th.modelData.words; font.pixelSize: 17; font.bold: true }
                            Rectangle { x: 8; anchors.bottom: parent.bottom; anchors.bottomMargin: 8; width: parent.width - 16; height: 4; radius: 2 * th.modelData.corner; color: "#30ffffff"
                                Rectangle { width: parent.width * 0.45; height: 4; radius: parent.radius; color: th.a } }
                        }
                    }
                }
            }

            Title { text: qsTr("Цвета") }
            Row {
                spacing: 10
                Repeater {
                    model: [[qsTr("Кнопки и полоса"), "accent"], [qsTr("Фон"), "bg"], [qsTr("Спетые слова"), "sung"]]
                    Card {
                        required property var modelData
                        width: col.third; height: 70
                        label: modelData[0]
                        on: box.part === modelData[1]
                        onClicked: box.part = modelData[1]
                        Rectangle { anchors.fill: parent; radius: 6 * player.roundCard; border.color: "#30ffffff"
                            color: parent.parent.modelData[1] === "accent" ? player.accent : parent.parent.modelData[1] === "bg" ? player.bg : box.sung }
                    }
                }
            }
            Row {
                spacing: 8
                Btn { label: box.own ? qsTr("Брать цвет от обложки") : qsTr("Сейчас — от обложки"); enabled: box.own; onClicked: { player.setLook(box.part, ""); box.pull() } }
                Rectangle {
                    width: 104; height: 36; radius: 8 * player.roundCard; color: "#14ffffff"
                    border.color: hex.activeFocus ? box.accent : "#20ffffff"
                    TextInput {
                        id: hex
                        objectName: "lookHex"
                        anchors.fill: parent; anchors.leftMargin: 12
                        verticalAlignment: TextInput.AlignVCenter
                        color: "#ececf4"; font.family: box.fontName; font.pixelSize: 14; maximumLength: 7; selectByMouse: true
                        Binding on text { value: box.now.toString(); when: !hex.activeFocus }
                        onTextEdited: box.typed(text)
                        onAccepted: box.forceActiveFocus()
                    }
                }
            }
            Row {                                    // быстрые цвета
                spacing: 8
                Repeater {
                    model: 12
                    Rectangle {
                        required property int index
                        width: 28; height: 28; radius: 14 * player.roundBtn
                        color: box.part === "bg" ? Qt.hsla(index / 12, 0.45, 0.11, 1) : Qt.hsla(index / 12, 0.85, 0.66, 1)
                        border.width: qm.containsMouse ? 2 : 1; border.color: qm.containsMouse ? "#ffffff" : "#30ffffff"
                        MouseArea { id: qm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { player.setLook(box.part, parent.color.toString()); box.pull() } }
                    }
                }
            }
            Slide { value: box.h; stops: box.seven(function (x) { return Qt.hsla(x === 1 ? 0 : x, 0.8, 0.55, 1) })
                onMoved: (v) => { box.h = Math.min(v, 0.999); if (box.s < 0.05) box.s = 0.5; box.put() } }
            Slide { value: box.s; stops: box.seven(function (x) { return Qt.hsla(box.h, x, box.part === "bg" ? 0.3 : 0.55, 1) })
                onMoved: (v) => { box.s = v; box.put() } }
            Slide { value: (box.l - box.lo) / (box.hi - box.lo); stops: box.seven(function (x) { return Qt.hsla(box.h, box.s, box.lo + (box.hi - box.lo) * x, 1) })
                onMoved: (v) => { box.l = box.lo + (box.hi - box.lo) * v; box.put() } }

            Title { text: qsTr("Фон") }
            Note { text: player.ownBg ? qsTr("Размытая обложка — видна, когда фон взят от обложки") : qsTr("Размытая обложка: нет → ярко") }
            Slide { enabled: !player.ownBg; opacity: enabled ? 1 : 0.35; value: box.look.back; onMoved: (v) => player.setLook("back", v) }
            Note { text: qsTr("Левая колонка: как фон → тёмная") }
            Slide { value: box.look.side / 0.7; onMoved: (v) => player.setLook("side", v * 0.7) }

            Title { text: qsTr("Углы") }
            Row {
                spacing: 10
                Repeater {
                    model: [[qsTr("Прямые"), 0], [qsTr("Чуть-чуть"), 0.4], [qsTr("Обычные"), 1], [qsTr("Круглые"), 2]]
                    Card {
                        id: cc
                        required property var modelData
                        width: col.quarter; height: 92; label: modelData[0]
                        on: Math.abs(box.look.corner - modelData[1]) < 0.05
                        onClicked: player.setLook("corner", modelData[1])
                        Rectangle { anchors.centerIn: parent; width: 48; height: 48; radius: 8 * cc.modelData[1]; color: Qt.alpha(box.accent, 0.55); border.color: box.accent; border.width: 2 }
                    }
                }
            }
            Slide { value: box.look.corner / 2; onMoved: (v) => player.setLook("corner", v * 2) }
            Rectangle {
                objectName: "lookPartsBtn"
                width: pl.implicitWidth + 44; height: 36; radius: 18 * player.roundBtn
                color: pa.containsMouse ? "#30ffffff" : "#18ffffff"
                Label { id: pl; x: 16; anchors.verticalCenter: parent.verticalCenter; text: qsTr("По частям"); font.weight: Font.DemiBold }
                Label { x: parent.width - 22; anchors.verticalCenter: parent.verticalCenter; text: "›"; font.pixelSize: 18
                    rotation: box.parts ? 90 : 0; Behavior on rotation { NumberAnimation { duration: 220 } } }
                MouseArea { id: pa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: box.parts = !box.parts }
            }
            Item {                                   // высота 0 — Column его пропускает
                objectName: "lookParts"
                width: parent.width; height: box.parts ? pg.implicitHeight : 0
                clip: true; enabled: box.parts
                Behavior on height { enabled: box.visible; NumberAnimation { duration: 220; easing.type: Easing.InOutCubic } }
                Grid {
                    id: pg
                    columns: width > 420 ? 2 : 1; columnSpacing: 16; rowSpacing: 8
                    width: parent.width
                    Repeater {
                        model: [[qsTr("Обложки"), "cor_cover"], [qsTr("Кнопки"), "cor_btn"], [qsTr("Карточки и строки"), "cor_card"], [qsTr("Окно и окошки"), "cor_win"]]
                        Column {
                            id: pt
                            required property var modelData
                            readonly property bool mine: box.look[modelData[1]] >= 0
                            width: (pg.width - (pg.columns - 1) * pg.columnSpacing) / pg.columns
                            Item {
                                width: parent.width; height: 30
                                Label { anchors.verticalCenter: parent.verticalCenter; text: pt.modelData[0]; width: parent.width - (pt.mine ? back.width : same.implicitWidth) - 8 }
                                Note { id: same; visible: !pt.mine; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: qsTr("как общая") }
                                Btn { id: back; objectName: "back-" + pt.modelData[1]; visible: pt.mine; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                    height: 28; label: qsTr("Как общая"); onClicked: player.setLook(pt.modelData[1], -1) }
                            }
                            Slide { opacity: pt.mine ? 1 : 0.45; value: (pt.mine ? box.look[pt.modelData[1]] : box.look.corner) / 2
                                onMoved: (v) => player.setLook(pt.modelData[1], v * 2) }
                        }
                    }
                }
            }

            Title { text: qsTr("Размер обложек") }
            Row {
                spacing: 10
                Repeater {
                    model: [[qsTr("Мелкие"), 150, 4], [qsTr("Обычные"), 210, 3], [qsTr("Крупные"), 280, 2], [qsTr("Огромные"), 360, 1]]
                    Card {
                        id: tc
                        required property var modelData
                        width: col.quarter; height: 92; label: modelData[0]
                        on: Math.abs(box.look.tile - modelData[1]) < 1
                        onClicked: player.setLook("tile", modelData[1])
                        Row {
                            anchors.centerIn: parent; spacing: 4
                            Repeater { model: tc.modelData[2]
                                Rectangle { width: Math.min(46, (76 - 4 * tc.modelData[2]) / tc.modelData[2] + 2); height: width; radius: 4 * player.roundCover; color: Qt.alpha(box.accent, 0.6) } }
                        }
                    }
                }
            }

            Title { text: qsTr("Полоса песни") }
            Row {
                spacing: 10
                Card { width: (col.width - 10) / 2; height: 76; label: qsTr("Волна"); on: box.look.strip === "wave"; onClicked: player.setLook("strip", "wave")
                    Bars { anchors.fill: parent } }
                Card { width: (col.width - 10) / 2; height: 76; label: qsTr("Линия"); on: box.look.strip === "line"; onClicked: player.setLook("strip", "line")
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 4; radius: 2 * player.round; color: "#40ffffff"
                        Rectangle { width: parent.width * 0.4; height: 4; radius: parent.radius; color: box.accent } } }
            }

            Title { text: qsTr("Шрифт ноты") }
            Grid {
                columns: 3; spacing: 10
                Repeater {
                    model: player.fonts
                    Card {
                        id: fc
                        required property string modelData
                        width: col.third; height: 46
                        // «Noto Sans» значит «обычный шрифт вида»: у нового это Commissioner, и второй раз его не показывать
                        readonly property string real: modelData === "Noto Sans" ? player.plain : modelData
                        visible: modelData !== "Commissioner" || player.plain !== "Commissioner"
                        on: player.face === real
                        onClicked: player.setLook("font", modelData)
                        Label { anchors.fill: parent; text: fc.real; font.family: fc.real; font.pixelSize: 15; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 9 }
                    }
                }
            }

            Title { text: qsTr("Слова песни в zen") }
            Grid {
                columns: 3; spacing: 10
                Repeater {
                    model: player.fonts
                    Card {
                        id: wc
                        required property string modelData
                        width: col.third; height: 46
                        on: box.look.words === modelData
                        onClicked: player.setLook("words", modelData)
                        Label { anchors.fill: parent; text: wc.modelData; color: box.sung; font.family: wc.modelData; font.pixelSize: 15; font.bold: true; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 9 }
                    }
                }
            }
            Note { text: qsTr("Размер слов: мельче → крупнее") }
            Slide { value: (box.look.wsize - 0.6) / 0.9; onMoved: (v) => player.setLook("wsize", 0.6 + v * 0.9) }
            Row {
                spacing: 10
                Repeater {
                    model: [[qsTr("Слева"), "left"], [qsTr("По центру"), "center"]]
                    Card {
                        id: ac
                        required property var modelData
                        width: (col.width - 10) / 2; height: 84; label: modelData[0]
                        on: box.look.align === modelData[1]
                        onClicked: player.setLook("align", modelData[1])
                        Column {
                            anchors.fill: parent; spacing: 7
                            Repeater { model: [0.5, 0.8, 0.35]
                                Rectangle { required property real modelData; required property int index
                                    width: ac.width * 0.8 * modelData; height: 7; radius: 3 * player.round; color: index === 1 ? box.sung : "#50ffffff"
                                    x: ac.modelData[1] === "center" ? (parent.width - width) / 2 : 0 } }
                        }
                    }
                }
            }

            Note { text: qsTr("Свечение спетых слов") }
            Row {
                spacing: 10
                Repeater { model: [[qsTr("Нет"), "off"], [qsTr("Мягкое"), "soft"], [qsTr("Яркое"), "bright"]]
                    Card { id: gcard; required property var modelData; objectName: "glow-" + modelData[1]; width: col.third; height: 46; on: box.look.glow === modelData[1]; onClicked: player.setLook("glow", modelData[1])
                        Label { anchors.fill: parent; text: gcard.modelData[0]; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } } }
            }

            Title { text: qsTr("Визуализатор") }
            Rectangle {                              // сами эффекты — отдельным листом: полсотни картинок здесь растянули бы настройки
                objectName: "lookFxBtn"
                readonly property int off: player.vizEffects.filter((v) => v.off).length
                width: Math.min(col.width, fl.implicitWidth + 48); height: 36; radius: 18 * player.roundBtn
                color: fa.containsMouse ? "#30ffffff" : "#18ffffff"
                Label { id: fl; x: 16; width: parent.width - 48; anchors.verticalCenter: parent.verticalCenter; font.weight: Font.DemiBold
                    text: parent.off ? qsTr("Какие эффекты показывать: выключено %1").arg(parent.off) : qsTr("Какие эффекты показывать: все") }
                Label { x: parent.width - 22; anchors.verticalCenter: parent.verticalCenter; text: "›"; font.pixelSize: 18 }
                MouseArea { id: fa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: box.effects = true }
            }

            Title { visible: player.canBetter; text: qsTr("Время слов") }
            Column {                                 // выбирать есть из чего, только если на компьютере стоит модель
                visible: player.canBetter
                width: parent.width; spacing: parent.spacing
                Row {
                    spacing: 10
                    Card { objectName: "wordsUsual"; width: (col.width - 10) / 2; height: 46; on: !player.better; onClicked: player.setBetter(false)
                        Label { anchors.fill: parent; text: qsTr("Как обычно"); verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } }
                    Card { objectName: "wordsBetter"; width: (col.width - 10) / 2; height: 46; on: player.better; onClicked: player.setBetter(true)
                        Label { anchors.fill: parent; text: qsTr("Точнее"); verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } }
                }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("«Точнее» — слова ищет другая модель: она чаще попадает точно в голос. Работает для твоих файлов и для песен с YouTube, если времени слов ещё нет в открытых базах.") }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Нагрузка: каждая песня считается один раз, 10–15 секунд, из них видеокарта занята полностью около 5. На это время нужно 2,3 ГБ видеопамяти и до 4 ГБ обычной. Это не больше, чем в режиме «Как обычно». Пока открыта игра, ничего не считается.") }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Слова загораются по буквам, вслед за голосом. Время каждого слова нота берёт из открытых баз Better Lyrics и LRCMux: им уходят только название песни, исполнитель, альбом и длина.") }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Если в базах песни нет, а она лежит на компьютере, нота сама находит слова в голосе — на видеокарте, около 15 секунд.") }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Если времени слов нет нигде, буквы идут примерно, по длине строки. По буквам или целой строкой — переключает клавиша K в zen.") }
            }

            Title { visible: player.canEar; text: qsTr("Время слов") }
            Column {                                 // ИИ, который слушает песню: у кого его нет — скачать, у кого есть — удалить
                objectName: "earBox"
                visible: player.canEar
                width: parent.width; spacing: parent.spacing
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Слова загораются по буквам, вслед за голосом. Время каждого слова нота берёт из открытых баз Better Lyrics и LRCMux: им уходят только название песни, исполнитель, альбом и длина.") }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Если в базах песни нет, время слов может поставить ИИ: он слушает песню прямо на твоём компьютере и никуда её не отправляет.") }
                Flow {
                    width: parent.width
                    spacing: 10
                    Btn { objectName: "earGet"; visible: !player.earReady && player.earState !== "work"; label: qsTr("Скачать ИИ (1,6 ГБ)"); onClicked: player.earInstall() }
                    Btn { objectName: "earStop"; visible: player.earState === "work"; label: qsTr("Отмена"); onClicked: player.earCancel() }
                    Btn { objectName: "earDel"; visible: player.earReady && player.earState !== "work"; label: qsTr("Удалить ИИ"); onClicked: player.earRemove() }
                    Label { objectName: "earText"; height: 36; verticalAlignment: Text.AlignVCenter; visible: text !== ""
                        text: player.earState === "work" ? qsTr("Скачиваю: %1 %").arg(player.earPercent) : player.earReady ? qsTr("ИИ стоит") : "" }
                }
                Rectangle {                          // ход
                    visible: player.earState === "work"
                    width: parent.width; height: 6; radius: 3; color: "#18ffffff"
                    Rectangle { width: parent.width * player.earPercent / 100; height: 6; radius: 3; color: box.accent }
                }
                Note { objectName: "earError"; visible: player.earState === "error"; color: "#ff9a9a"; width: parent.width; wrapMode: Text.Wrap; text: player.earError }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Каждая песня считается один раз, когда открываешь её в zen: на обычном процессоре 1–3 минуты, нужно 3,5 ГБ свободной памяти. Видеокарта не нужна. Пока открыта игра, ничего не считается. На диске ИИ занимает 2,3 ГБ.") }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Если времени слов нет нигде, буквы идут примерно, по длине строки. По буквам или целой строкой — переключает клавиша K в zen.") }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Модели: MMS (Meta, лицензия CC BY-NC 4.0, только для некоммерческого использования) и Demucs (Meta, MIT). Качаются прямо у авторов.") }
            }

            Title { visible: player.shared.possible; text: qsTr("Общее время слов") }
            Column {                                 // готовое время от других и своё — другим; всё только с согласия
                objectName: "shareBox"
                readonly property var sh: player.shared
                visible: sh.possible
                width: parent.width; spacing: parent.spacing
                id: shareCol
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Если песню уже разобрал ИИ у кого-то другого, время слов можно взять готовым: сразу и без нагрузки на компьютер. Пока оба выключателя выключены, нота к этому серверу не обращается.") }
                Switch { objectName: "shareTake"; label: qsTr("Брать готовое время"); on: shareCol.sh.taking; onClicked: shareCol.sh.setTaking(!shareCol.sh.taking) }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Когда открываешь песню в zen и времени слов для неё нет, на сервер уходят 4 знака из 64 от отпечатка её текста. По ним не узнать точно, что ты слушаешь.") }
                Switch { objectName: "shareGive"; label: qsTr("Делиться своим"); on: shareCol.sh.giving; onClicked: shareCol.sh.setGiving(!shareCol.sh.giving) }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Уходят время каждой буквы, длина песни и отпечаток текста. Не уходят сама песня, её название, исполнитель, текст и твоё имя. Но если текст песни известен, по отпечатку можно понять, что это за песня.") }
                Flow {
                    width: parent.width; spacing: 10
                    Btn { objectName: "shareOld"; visible: shareCol.sh.giving && shareCol.sh.old > 0; label: qsTr("Отдать старые (%1)").arg(shareCol.sh.old); onClicked: shareCol.sh.giveOld() }
                    Btn { objectName: "shareWipe"; visible: shareCol.sh.sent + shareCol.sh.waiting > 0 && shareCol.sh.wiping === 0; label: qsTr("Убрать с сервера"); onClicked: shareCol.sh.wipe() }
                    Btn { objectName: "shareWrong"; visible: player.timeTaken; label: qsTr("Время неверное"); onClicked: shareCol.sh.wrong() }
                }
                Note { objectName: "shareText"; visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; color: "#ececf4"
                    text: shareCol.sh.wiping > 0 ? qsTr("Удаляю с сервера, осталось: %1").arg(shareCol.sh.wiping)
                        : shareCol.sh.sent + shareCol.sh.waiting > 0 ? qsTr("Отправлено: %1, ждёт отправки: %2").arg(shareCol.sh.sent).arg(shareCol.sh.waiting) : "" }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Сервер ноты стоит у Cloudflare: она, как любой сайт, видит адрес твоей сети, а сервер ноты его не записывает. Удалённое ещё до 7 дней может лежать в резервных копиях.") }
            }

            Title { text: qsTr("Значок") }
            Grid {
                id: iconGrid
                columns: col.width < 440 ? 3 : 5; spacing: 10
                Repeater { model: [["classic", qsTr("Обычный")], ["red", qsTr("Красный")], ["orange", qsTr("Оранжевый")], ["green", qsTr("Зелёный")], ["blue", qsTr("Синий")],
                                   ["pink", qsTr("Розовый")], ["light", qsTr("Светлый")], ["black", qsTr("Чёрный")], ["system", qsTr("Как в системе")]]
                    Card { id: icard; required property var modelData; objectName: "icon-" + modelData[0]; width: (col.width - 10 * (iconGrid.columns - 1)) / iconGrid.columns; height: 96; on: player.icon === modelData[0]; onClicked: player.setIcon(modelData[0])
                        Image { anchors { horizontalCenter: parent.horizontalCenter; top: parent.top }
                            width: 52; height: 52; sourceSize: Qt.size(104, 104); source: player.iconPics[icard.modelData[0]] || ""; asynchronous: true; fillMode: Image.PreserveAspectFit }
                        Label { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: -3 }
                            width: icard.width - 6; text: icard.modelData[1]; font.pixelSize: 12; elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter } } }
            }
            Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Меняется в доке и в списке программ, секунд через семь: окно при этом мигнёт. «Как в системе» берёт музыкальный значок из твоей темы, а если её нет — цвет системы.") }

            Title { text: qsTr("Что в ноте") }
            Row {
                spacing: 10
                Repeater { model: [["yt", qsTr("Только YouTube Music")], ["both", qsTr("И моя музыка тоже")]]
                    Card { id: mcard; required property var modelData; objectName: "music-" + modelData[0]; width: (col.width - 10) / 2; height: 46
                        on: (player.music === "yt") === (modelData[0] === "yt"); onClicked: if (!on) player.setMusic(modelData[0])
                        Label { anchors.fill: parent; text: mcard.modelData[1]; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 9 } } }
            }
            Item {                                          // выезжает и прячется плавно
                id: firstBox; readonly property bool on: player.music !== "yt"
                width: parent.width; height: on ? firstCol.height : 0; opacity: on ? 1 : 0; visible: height > 0; clip: true
                Behavior on height { enabled: box.shown; NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
                Behavior on opacity { enabled: box.shown; NumberAnimation { duration: 240 } }
                Column { id: firstCol; width: parent.width; spacing: col.spacing
            Note { text: qsTr("При запуске открывать:") }
            Row {
                spacing: 10
                Repeater { model: [["both", "YouTube Music"], ["files", qsTr("Моя музыка")]]
                    Card { id: ocard; required property var modelData; objectName: "first-" + modelData[0]; width: (col.width - 10) / 2; height: 46; on: player.music === modelData[0]; onClicked: player.setMusic(modelData[0])
                        Label { anchors.fill: parent; text: ocard.modelData[1]; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } } }
            }
                }
            }
            Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Моя музыка — файлы из папки «Музыка» на компьютере. Меняется сразу, песня играет дальше.") }

            Title { text: qsTr("Язык") }
            Row {
                spacing: 10
                Repeater { model: [["Русский", "ru"], ["Українська", "uk"], ["English", "en"]]
                    Card { id: lcard; required property var modelData; objectName: "lang-" + modelData[1]; width: (col.width - 20) / 3; height: 46; on: player.lang === modelData[1]; onClicked: player.setLang(modelData[1])
                        Label { anchors.fill: parent; text: lcard.modelData[0]; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } } }
            }
            Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Нота перезапустится сама, песня останется та же.") }

            Title { text: qsTr("Песни с YouTube") }
            Row {
                spacing: 10
                Repeater { model: [[true, qsTr("Сохранять на компьютер")], [false, qsTr("Ничего не сохранять")]]
                    Card { id: kcard; required property var modelData; objectName: "keep-" + modelData[0]; width: (col.width - 10) / 2; height: 46
                        on: player.keepSongs === modelData[0]; onClicked: player.setKeepSongs(modelData[0])
                        Label { anchors.fill: parent; text: kcard.modelData[1]; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 9 } } }
            }
            Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Сохранённая песня в следующий раз включается сразу и без интернета, места уходит не больше 2 ГБ. «Ничего не сохранять» сотрёт и то, что уже скачано.") }

            Title { text: qsTr("ИИ-треки") }
            Column {
                id: aiCol; objectName: "aiBox"
                readonly property var no: browser.noAi
                property bool all: false             // список тех, кого спрятал список, раскрыт
                width: parent.width; spacing: parent.spacing
                onVisibleChanged: if (visible) no.look()
                Switch { objectName: "aiHide"; label: qsTr("Не показывать ИИ-треки"); on: aiCol.no.on; onClicked: aiCol.no.setOn(!aiCol.no.on) }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Прячутся в похожих, поиске, на главной и в подборках YouTube Music. Твои файлы, плейлисты, библиотеку и историю нота не трогает. Попался ИИ — правая кнопка мыши по песне, «Это ИИ»: этого исполнителя больше не будет.") }
                component Who: Item {                // исполнитель и «Вернуть»
                    id: who
                    required property var modelData
                    width: aiCol.width; height: 40
                    Label { anchors.verticalCenter: parent.verticalCenter; width: parent.width - bb.width - 12; text: who.modelData.name }
                    Btn { id: bb; objectName: "aiBack"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; height: 30; label: qsTr("Вернуть"); onClicked: aiCol.no.back(who.modelData.id) }
                }
                Note { visible: aiCol.no.on && aiCol.no.marked.length > 0; text: qsTr("Отмечены тобой:") }
                Repeater { model: aiCol.no.on ? aiCol.no.marked : []; Who {} }
                Btn { objectName: "aiMet"; visible: aiCol.no.on && aiCol.no.met.length > 0
                    label: aiCol.all ? qsTr("Свернуть") : qsTr("Кого спрятал список: %1").arg(aiCol.no.met.length); onClicked: aiCol.all = !aiCol.all }
                Repeater { model: aiCol.no.on && aiCol.all ? aiCol.no.met : []; Who {} }
                Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Кто ИИ, нота знает из открытого списка Soul Over AI (souloverai.com, лицензия CC BY 4.0, взяты только имена и каналы). Его составляют люди: в нём есть не все и бывают ошибки.") }
            }

            Title { text: qsTr("Клипы") }
            Row {
                spacing: 10
                Repeater { model: [["auto", qsTr("Качество по интернету")], ["thrifty", qsTr("Экономно")], ["off", qsTr("Без клипов")]]
                    Card { id: vcard; required property var modelData; objectName: "clips-" + modelData[0]; width: (col.width - 20) / 3; height: 46
                        on: player.clip.how === modelData[0]; onClicked: player.clip.setHow(modelData[0])
                        Label { anchors.fill: parent; anchors.margins: 4; text: vcard.modelData[1]; wrapMode: Text.WordWrap; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter; fontSizeMode: Text.Fit; minimumPixelSize: 9 } } }
            }
            Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Клипы на компьютер не сохраняются.") }

            Title { text: qsTr("Табы для гитары (Songsterr)") }
            Row {
                spacing: 10
                Card { objectName: "tabsOn"; width: (col.width - 10) / 2; height: 46; on: browser.tabsOn; onClicked: browser.setTabs(true)
                    Label { anchors.fill: parent; text: qsTr("Показывать кнопки"); verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } }
                Card { objectName: "tabsOff"; width: (col.width - 10) / 2; height: 46; on: !browser.tabsOn; onClicked: browser.setTabs(false)
                    Label { anchors.fill: parent; text: qsTr("Не нужно"); verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } }
            }
            Note { width: parent.width; wrapMode: Text.Wrap; text: qsTr("Табы откроются в браузере: у песни — по правой кнопке мыши, у исполнителя — кнопкой на его странице.") }

            Title { visible: browser.canLinks; width: parent.width; wrapMode: Text.Wrap; text: qsTr("Ссылки YouTube Music из Telegram и других программ") }
            Row {
                visible: browser.canLinks
                spacing: 10
                Card { objectName: "linksOn"; width: (col.width - 10) / 2; height: 46; on: browser.linksOn; onClicked: browser.setLinks(true)
                    Label { anchors.fill: parent; text: qsTr("Открывать в ноте"); verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } }
                Card { objectName: "linksOff"; width: (col.width - 10) / 2; height: 46; on: !browser.linksOn; onClicked: browser.setLinks(false)
                    Label { anchors.fill: parent; text: qsTr("В браузере"); verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } }
            }
            Note { visible: browser.canLinks; width: parent.width; wrapMode: Text.Wrap; text: qsTr("Остальные ссылки по-прежнему открывает твой браузер.") }
        }
    }

    // ---------- пример ----------
    Column {
        id: demo
        visible: box.wide
        width: Math.min(430, box.width * 0.42)
        anchors.right: parent.right; anchors.rightMargin: 28
        anchors.top: top.bottom; anchors.topMargin: 6
        spacing: 12
        readonly property real room: (box.height - top.height - 16 - 24 - 40 - spacing * 3) / 2

        Note { text: qsTr("Пример: библиотека") }
        Rectangle {                                  // маленькая нота
            id: mini; objectName: "lookMini"
            width: parent.width; height: Math.max(150, Math.min(demo.room, 290))
            radius: 15 * player.roundWin; color: player.bg; border.color: "#30ffffff"; clip: true
            Image { anchors.fill: parent; anchors.margins: 1; source: player.backUrl; opacity: box.look.back
                layer.enabled: mini.radius > 1; layer.effect: ShaderEffect {      // clip углы не скругляет
                    fragmentShader: "shaders/corners.frag.qsb"
                    property var source
                    property real radius: mini.radius - 1
                    property size res: Qt.size(width, height)
                } }
            Rectangle { id: ms; x: 1; y: 1; width: 92; height: parent.height - 47; topLeftRadius: 15 * player.roundWin; color: Qt.rgba(0, 0, 0, box.look.side)
                Column { x: 8; y: 12; spacing: 8
                    Rectangle { width: 76; height: 18; radius: 5 * player.roundCard; color: Qt.alpha(box.accent, 0.25); border.color: Qt.alpha(box.accent, 0.7) }
                    Repeater { model: [qsTr("Моя музыка"), qsTr("Исполнитель"), qsTr("Альбом")]
                        Label { required property string modelData; required property int index; width: 78; text: modelData; font.pixelSize: 11; font.bold: index === 0; color: index === 0 ? "#ffffff" : (player.fresh ? "#c4ffffff" : "#b0b0c0") } } }
            }
            Item {
                anchors.left: ms.right; anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: mb.top; anchors.margins: 12; clip: true
                Grid {
                    id: mg
                    readonly property real cell: box.look.tile * 0.38
                    columns: Math.max(1, Math.floor((parent.width + 10) / (cell + 10)))
                    spacing: 10
                    readonly property real side: (parent.width + 10) / columns - 10
                    Repeater { model: mg.columns * 3
                        Column { id: cellCol; required property int index; spacing: 4
                            Pic { n: cellCol.index; width: mg.side; height: mg.side; radius: 5 * player.roundCover }
                            Label { width: mg.side; font.pixelSize: 11; font.bold: true; text: box.samples.length ? box.samples[cellCol.index % box.samples.length].title : qsTr("Альбом") } } }
                }
            }
            Rectangle { id: mb; anchors.bottom: parent.bottom; anchors.bottomMargin: 1; x: 1; width: parent.width - 2; height: 46; bottomLeftRadius: 15 * player.roundWin; bottomRightRadius: 15 * player.roundWin; color: "#50000000"
                Pic { x: 10; y: 8; n: 0; width: 30; height: 30; radius: 4 * player.roundCover }
                Bars { id: demoWave; property real part: box.look.strip === "wave" ? 1 : 0; Behavior on part { NumberAnimation { duration: 420; easing.type: Easing.InOutCubic } }
                    visible: part > 0; opacity: Math.min(1, part * 2.5); transform: Scale { origin.y: demoWave.height / 2; yScale: 0.15 + 0.85 * demoWave.part }
                    x: 52; width: parent.width - 100; height: 18; anchors.verticalCenter: parent.verticalCenter }
                Rectangle { opacity: 1 - demoWave.part; x: 52; width: parent.width - 100; height: 4; radius: 2 * player.round; color: "#40ffffff"; anchors.verticalCenter: parent.verticalCenter
                    Rectangle { width: parent.width * 0.4; height: 4; radius: parent.radius; color: box.accent } }
                Rectangle { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; width: 24; height: 24; radius: 12 * player.roundBtn; color: player.fresh ? box.hot : box.accent
                    Text { textFormat: Text.PlainText; anchors.centerIn: parent; text: "▶"; font.pixelSize: 10; color: "#0c0c12" } }
            }
        }
        Note { text: qsTr("Пример: слова в zen") }
        Rectangle {
            width: parent.width; height: Math.max(140, Math.min(demo.room, 230))
            radius: 15 * player.roundWin; border.color: "#30ffffff"; clip: true
            gradient: Gradient {
                GradientStop { position: 0; color: Qt.lighter(player.bg, 1.35) }
                GradientStop { position: 1; color: Qt.darker(player.bg, 1.5) }
            }
            Pic { id: zc; x: 16; anchors.verticalCenter: parent.verticalCenter; n: 0; width: Math.min(130, parent.height - 40); height: width; radius: 7 * player.roundCover }
            Column {
                anchors.left: zc.right; anchors.leftMargin: 18; anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                Repeater {
                    model: [qsTr("строка, что была"), "<font color='" + box.sung + qsTr("'>эту уже</font> поют"), qsTr("а эта следующая"), qsTr("и ещё одна")]
                    Text { id: sample; required property string modelData; required property int index
                        Loader { active: sample.index === 1 && box.look.glow !== "off"; anchors.fill: parent; z: -1
                            sourceComponent: Text { textFormat: Text.StyledText; text: sample.modelData; color: "transparent"; font: sample.font; wrapMode: sample.wrapMode; horizontalAlignment: sample.horizontalAlignment
                                layer.enabled: true
                                layer.effect: MultiEffect { readonly property bool bright: box.look.glow === "bright"
                                    blurEnabled: true; blur: 1; blurMax: bright ? 28 : 16; brightness: bright ? 0.35 : 0.1; opacity: bright ? 1 : 0.6 } } }
                        width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.StyledText; text: modelData
                        horizontalAlignment: box.look.align === "center" ? Text.AlignHCenter : Text.AlignLeft
                        font.family: box.look.words; font.weight: index === 1 ? Font.ExtraBold : Font.Normal
                        font.pixelSize: (index === 1 ? 24 : 14) * box.look.wsize
                        color: index === 1 ? "#f4f1ea" : index === 0 ? "#5d5a66" : "#9a96a6" }
                }
            }
        }
    }

    // ---------- какие эффекты показывать ----------
    Rectangle {
        id: fx
        objectName: "lookFx"
        property bool over: false                    // вкладка: сами эффекты / узоры поверх них
        readonly property var list: player.vizEffects.filter((v) => v.over === over)
        readonly property int off: list.filter((v) => v.off).length
        anchors.fill: parent
        color: Qt.tint(Qt.rgba(player.bg.r, player.bg.g, player.bg.b, 1), "#0affffff")
        visible: opacity > 0; enabled: box.effects
        opacity: box.effects ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        onEnabledChanged: if (enabled) grid.contentY = 0
        onOverChanged: grid.contentY = 0
        MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = true; onPressed: box.forceActiveFocus() }
        Item {
            id: fxTop
            x: 28; y: 10; width: parent.width - 56; height: 44
            Label { text: qsTr("Эффекты визуализатора"); font.pixelSize: 24; font.bold: true; anchors.verticalCenter: parent.verticalCenter; width: Math.max(0, parent.width - fxBack.width - 12); fontSizeMode: Text.HorizontalFit; minimumPixelSize: 15 }
            Btn { id: fxBack; objectName: "fxBack"; label: qsTr("Назад"); anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; onClicked: box.effects = false }
        }
        Flow {
            id: fxTabs
            x: 28; anchors.top: fxTop.bottom; anchors.topMargin: 6; width: parent.width - 56; spacing: 8
            Repeater {
                model: [[qsTr("Эффекты"), false], [qsTr("Узоры поверх"), true]]
                Btn { required property var modelData; required property int index
                    objectName: "fxTab" + index; label: modelData[0]; border.width: fx.over === modelData[1] ? 2 : 0; border.color: box.accent; onClicked: fx.over = modelData[1] }
            }
            Btn { objectName: "fxAll"; label: qsTr("Включить все"); visible: fx.off > 0; onClicked: player.vizAllOn(fx.over) }
        }
        Note { id: fxNote; x: 28; anchors.top: fxTabs.bottom; anchors.topMargin: 10; width: parent.width - 56; wrapMode: Text.WordWrap
            text: fx.over ? qsTr("Узор иногда ложится поверх эффекта. Щёлкни по тому, который не нравится, — больше не появится.") : qsTr("Щёлкни по эффекту, который не нравится, — больше не появится. Ещё щелчок — вернётся.") }
        GridView {
            id: grid
            objectName: "fxGrid"
            x: 28; anchors.top: fxNote.bottom; anchors.topMargin: 12; anchors.bottom: parent.bottom
            width: parent.width - 28 - 12
            readonly property int cols: Math.max(2, Math.floor(width / 178))
            cellWidth: Math.floor((width - 16) / cols); cellHeight: Math.round((cellWidth - 10) * 0.625) + 40
            clip: true; boundsBehavior: Flickable.StopAtBounds
            model: fx.list.length                    // число, а не список: щелчок не пересоздаёт плитки и не сбивает прокрутку
            ScrollBar.vertical: ScrollBar { policy: grid.contentHeight > grid.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Item {
                id: tile
                required property int index
                readonly property var v: fx.list[index] || ({ file: "", name: "", pic: "", off: false })
                objectName: "fxTile" + index
                width: grid.cellWidth; height: grid.cellHeight
                Rectangle {
                    id: shot
                    width: parent.width - 10; height: Math.round(width * 0.625); radius: 10 * player.roundCard; color: "#000000"
                    Image { anchors.fill: parent; source: tile.v.pic; asynchronous: true; smooth: true; mipmap: true
                        opacity: tile.v.off ? 0.22 : 1
                        Behavior on opacity { NumberAnimation { duration: 160 } }
                        layer.enabled: shot.radius > 0; layer.effect: ShaderEffect {
                            fragmentShader: "shaders/corners.frag.qsb"
                            property var source
                            property real radius: shot.radius
                            property size res: Qt.size(width, height)
                        } }
                    Rectangle {                      // перечёркнуто
                        visible: tile.v.off; anchors.centerIn: parent; width: 40; height: 40; radius: 20; color: "transparent"; border.width: 3; border.color: "#e0ffffff"
                        Rectangle { anchors.centerIn: parent; width: 36; height: 3; color: "#e0ffffff"; rotation: 45 }
                    }
                    Rectangle { anchors.fill: parent; radius: shot.radius; color: "transparent"; border.width: ta.containsMouse ? 2 : 1; border.color: ta.containsMouse ? box.accent : "#18ffffff" }
                }
                Label { anchors.top: shot.bottom; anchors.topMargin: 6; x: 4; width: shot.width - 8; text: tile.v.name; font.pixelSize: 13; color: tile.v.off ? (player.fresh ? "#c4ffffff" : "#80808f") : "#ececf4"; font.strikeout: tile.v.off }
                MouseArea { id: ta; anchors.fill: shot; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { box.forceActiveFocus(); player.vizToggle(tile.v.file) } }
            }
        }
    }
}
