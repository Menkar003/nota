import QtQuick
import QtQuick.Effects
import QtQuick.Shapes
import Nota

// zen: обложка, текст с караоке, фон по жанру / спектр
Item {
    id: zen
    property int barH: 150
    property real rightInset: 0    // место под очередь справа (едет вместе с ней)
    property int insetTarget: 0    // каким оно станет
    // хватает места — строки сжимаются вместе с выезжающей очередью (lyrBox.smooth), переносы не меняются;
    // тесно — текст переносится по-новому один раз, пока погашен
    property int lyrInset: 0
    property real lyrFade: 1
    onInsetTargetChanged: if (visible && !lyrBox.smooth) reflow.restart(); else lyrInset = insetTarget
    SequentialAnimation {
        id: reflow
        NumberAnimation { target: zen; property: "lyrFade"; to: 0; duration: 130 }
        ScriptAction { script: zen.lyrInset = zen.insetTarget }
        PauseAnimation { duration: 60 }
        NumberAnimation { target: zen; property: "lyrFade"; to: 1; duration: 240; easing.type: Easing.OutCubic }
    }
    property int topInset: 0       // место под шапку окна
    property bool vizFull: false   // только визуализатор: обложку и текст спрятать
    property real spin: 0          // поворот пластинки (новый вид), общий с библиотекой
    readonly property bool discSeen: peek.visible
    readonly property int moveMs: 450          // обложка ↔ пластинка: всё едет вместе
    property color accent: player.accent
    Behavior on accent { ColorAnimation { duration: 700 } }
    readonly property bool waveOn: player.view === "wave"            // только обложка посередине и волна сквозь неё
    readonly property bool solo: player.lyrState !== "ok" || waveOn
    readonly property string fontName: player.face
    readonly property string lyrFont: player.look.words
    // спетое всегда светлее неспетого: цвет обложки высветляется до нужной яркости, у серой обложки он просто белый
    readonly property color sung: player.look.sung !== "" ? player.look.sung : Math.max(accent.r, accent.g, accent.b) - Math.min(accent.r, accent.g, accent.b) < 0.07 ? "#ffffff" : lifted(hot, 0.74)
    // выбрал сам тёмный цвет — тогда наоборот, неспетое остаётся светлым
    // новый вид: неспетое белое, а цветное спетое видно и так; если же спетое само почти белое (серая обложка) — неспетое тусклее
    readonly property bool pale: Math.max(sung.r, sung.g, sung.b) - Math.min(sung.r, sung.g, sung.b) < 0.2
    readonly property color unsung: lum(sung) < 0.62 || player.fresh && !pale ? "#f4f1ea" : player.fresh ? "#80f4f1ea" : "#9d99a8"
    function lum(c) { return 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b }
    function lifted(c, want) {
        var l = lum(c), t = l < want ? (want - l) / (1 - l) : 0
        return Qt.rgba(c.r + (1 - c.r) * t, c.g + (1 - c.g) * t, c.b + (1 - c.b) * t, 1)
    }
    // яркая версия цвета обложки — для спетых слов (как оранжевый в макете)
    readonly property color hot: Qt.hsla(accent.hslHue, Math.max(accent.hslSaturation, 0.65), 0.64, 1)
    // кнопки zen: оттенок песни; у серой обложки цвета нет — и кнопки серые
    function tone(sat, light) { return Qt.hsla(Math.max(0, accent.hslHue), accent.hslSaturation < 0.08 ? accent.hslSaturation : Math.min(sat, accent.hslSaturation + 0.25), light, 1) }
    readonly property color btn: tone(0.42, 0.13)
    readonly property color btnHi: tone(0.42, 0.22)
    readonly property color btnOn: tone(0.65, 0.36)
    readonly property color btnOnHi: tone(0.65, 0.42)
    readonly property color btnText: tone(0.60, 0.82)

    function esc(s) {
        return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    }

    // ритм: вспышка свечения на каждую долю
    readonly property real beatX: player.bpm > 0 ? (player.position - player.phase) / (60 / player.bpm) : 0
    readonly property bool beatOn: !player.paused && player.bpm > 0 && (beatX - Math.floor(beatX)) < 0.18
    onBeatOnChanged: if (beatOn) glowPulse.restart()
    NumberAnimation { id: glowPulse; target: glow; property: "beat"; from: 1; to: 0; duration: 450; easing.type: Easing.OutQuad }

    readonly property color c0: player.ownBg ? Qt.lighter(player.bg, 1.35) : Qt.alpha(Qt.hsla(zen.accent.hslHue, Math.min(zen.accent.hslSaturation, 0.45), 0.17, 1), 0.95)
    readonly property color c1: player.ownBg ? player.bg : Qt.alpha(Qt.hsla(zen.accent.hslHue, Math.min(zen.accent.hslSaturation, 0.35), 0.08, 1), 0.85)
    readonly property color c2: player.ownBg ? Qt.darker(player.bg, 1.5) : "#0c0c12"
    Shape {      // общий градиент: тёплое пятно цвета обложки слева сверху → тёмные края (как в макете)
        id: wash
        anchors.fill: parent
        // новый вид: позади уже плывёт обложка — здесь лишь лёгкая тень; фон убавили ползунком — градиент возвращается
        opacity: player.fresh && player.backUrl !== "" ? 1 - 0.85 * Math.min(1, player.look.back) : 1
        readonly property real cx: width * 0.22
        readonly property real cy: height * 0.30
        readonly property real r: Math.max(width, height) * 0.95
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: wash.cx; centerY: wash.cy; focalX: wash.cx; focalY: wash.cy
                centerRadius: wash.r; focalRadius: 0
                GradientStop { position: 0; color: zen.c0 }
                GradientStop { position: 0.45; color: zen.c1 }
                GradientStop { position: 1; color: zen.c2 }
            }
            startX: 0; startY: 0
            PathLine { x: wash.width; y: 0 }
            PathLine { x: wash.width; y: wash.height }
            PathLine { x: 0; y: wash.height }
            PathLine { x: 0; y: 0 }
        }
    }
    Rectangle {  // жар снизу
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: parent.height * 0.36
        visible: !player.fresh
        gradient: Gradient {
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 0.55; color: Qt.alpha(zen.hot, 0.10) }
            GradientStop { position: 1; color: Qt.alpha(zen.hot, 0.22) }
        }
    }

    Shape {      // свечение за обложкой
        id: glow
        property real beat: 0
        anchors.fill: parent
        opacity: zen.vizFull || player.fresh ? 0 : 0.30 + 0.18 * beat
        visible: opacity > 0
        readonly property real cx: coverBox.x + coverBox.width / 2
        readonly property real cy: coverBox.y + coverBox.height / 2
        readonly property real r: coverBox.width * 1.05
        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: glow.cx; centerY: glow.cy; focalX: glow.cx; focalY: glow.cy
                centerRadius: glow.r; focalRadius: 0
                GradientStop { position: 0; color: Qt.alpha(zen.accent, 0.55) }
                GradientStop { position: 0.45; color: Qt.alpha(zen.accent, 0.18) }
                GradientStop { position: 1; color: "transparent" }
            }
            startX: 0; startY: 0
            PathLine { x: glow.width; y: 0 }
            PathLine { x: glow.width; y: glow.height }
            PathLine { x: 0; y: glow.height }
            PathLine { x: 0; y: 0 }
        }
    }

    Image {   // обложка для эффектов «живая обложка»
        id: vizCover
        source: player.coverUrl
        sourceSize.width: 1024
        visible: false
    }
    // визуализатор: основа (свой шейдер или обложка) → иногда фильтр поверх (шейдер из коллекции)
    // клавиша I по кругу → «визуализатор», V — новая комбинация, Shift+V — прошлая
    property real vizBeat: 0
    NumberAnimation on vizBeat { id: vizBeatAnim; running: false; from: 0.35; to: 0; duration: 900; easing.type: Easing.OutCubic }   // мягкая вспышка на долю
    Item {
        id: vizLayer
        anchors.fill: parent
        // с обложкой и текстом — приглушённый фон; «только визуализатор» — в полную силу
        opacity: player.view !== "viz" ? 0 : (zen.vizFull ? 0.95 : 0.45)
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 600 } }

        Item {   // основа
            id: vizBase
            anchors.fill: parent
            Image {
                anchors.fill: parent
                visible: player.vizFile === ""
                source: player.coverUrl
                sourceSize.width: 1024
                fillMode: Image.PreserveAspectCrop
            }
            ShaderEffect {
                id: viz
                anchors.fill: parent
                visible: player.vizFile !== ""
                fragmentShader: player.vizFile
                property real iTime: player.vizTime
                property real bass: player.vizBass
                property real mid: player.vizMid
                property real treb: player.vizTreb
                property real beat: zen.vizBeat
                property size iRes: Qt.size(width, height)
                readonly property var bb: player.vizBands
                property vector4d b0: Qt.vector4d(bb[0], bb[1], bb[2], bb[3])
                property vector4d b1: Qt.vector4d(bb[4], bb[5], bb[6], bb[7])
                property vector4d b2: Qt.vector4d(bb[8], bb[9], bb[10], bb[11])
                property vector4d b3: Qt.vector4d(bb[12], bb[13], bb[14], bb[15])
                property color tint: zen.hot
            }
        }
        ShaderEffectSource {   // кадр основы — вход для фильтра
            id: vizBaseTex
            sourceItem: vizBase
            hideSource: player.vizFilter !== ""
            live: true
            visible: false
        }
        ShaderEffect {   // фильтр (шейдеры lostjared/shaders: u_*)
            anchors.fill: parent
            visible: player.vizFilter !== ""
            fragmentShader: player.vizFilter
            property real u_time: player.vizTime
            property real u_bass: player.vizBass
            property real u_mid: player.vizMid
            property real u_treb: player.vizTreb
            property real u_loud: (player.vizBass + player.vizMid + player.vizTreb) / 3
            property real u_beat: zen.vizBeat
            property var avg: player.vizAvg
            property real u_abass: avg[0]
            property real u_amid: avg[1]
            property real u_atreb: avg[2]
            property real u_aloud: (avg[0] + avg[1] + avg[2]) / 3
            property size u_res: Qt.size(width, height)
            property var u_src: vizBaseTex
        }
    }
    Connections {
        target: zen
        function onBeatOnChanged() { if (zen.beatOn && player.view === "viz") vizBeatAnim.restart() }
    }

    SceneView {
        objectName: "scene"
        anchors.fill: parent
        opacity: player.view === "scene" && player.hasScene ? 0.9 : 0
        Behavior on opacity { NumberAnimation { duration: 600 } }
    }

    // спектр сейчас виден? (тогда текст заканчивается над ним)
    readonly property bool specShown: player.view === "spectrum" || (player.view === "scene" && !player.hasScene)

    SpectrumView {
        id: spec
        objectName: "spectrum"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: zen.barH
        height: parent.height * (zen.solo ? 0.22 : 0.12)
        color: zen.accent
        opacity: zen.solo ? 0.5 : 0.3
        Behavior on height { NumberAnimation { duration: 500 } }
    }

    // ---------- волна проходит позади обложки (на саму обложку не заходит) ----------
    SoftWave {
        id: wave
        objectName: "softWave"
        anchors.left: parent.left; anchors.right: parent.right
        height: coverBox.side * 1.05
        y: coverBox.y + (coverBox.height - height) / 2
        opacity: zen.waveOn && player.title !== "" ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 500 } }
        ShaderEffect {
            anchors.fill: parent
            fragmentShader: "shaders/wave.frag.qsb"
            property real kind: player.waveKind
            property real bold: player.fresh ? 1 : 0        // толстые яркие линии без свечения
            property real squeeze: player.spin ? 1 : 0.33
            Behavior on squeeze { NumberAnimation { duration: 600; easing.type: Easing.InOutCubic } }
            property size res: Qt.size(width, height)
            property point cover: Qt.point(coverBox.x + coverBox.width / 2, coverBox.width / 2)
            readonly property var b: wave.bands
            function v4(i) { return Qt.vector4d(b[i], b[i + 1], b[i + 2], b[i + 3]) }
            property vector4d f0: v4(0)
            property vector4d f1: v4(4)
            property vector4d f2: v4(8)
            property vector4d f3: v4(12)
            property vector4d f4: v4(16)
            property vector4d f5: v4(20)
            property vector4d s0: v4(24)
            property vector4d s1: v4(28)
            property vector4d s2: v4(32)
            property vector4d s3: v4(36)
            property vector4d s4: v4(40)
            property vector4d s5: v4(44)
            property color tint: Qt.lighter(zen.hot, 1.12)
            readonly property var r: player.waveRnd
            property vector4d rnd: Qt.vector4d(r[0], r[1], r[2], r[3])
        }
    }

    // ---------- обложка ----------
    // вращение вокруг вертикальной оси: лицом и оборотом задерживается, ребром проскакивает; на паузе встаёт лицом
    readonly property bool spinning: waveOn && player.spin && !player.paused && visible && !clipOn      // за клипом коробки не видно
    property real turn: 0          // 0..360, равномерно
    readonly property real yaw: turn - 20 * Math.sin(turn * Math.PI / 90)
    readonly property bool rear: yaw > 90 && yaw < 270
    property string rearUrl: ""
    property var rearInfo: null     // нет скана — оборот как у диска: список песен альбома
    function findRear() {
        rearUrl = waveOn && player.spin ? player.rearCover() : ""
        rearInfo = waveOn && player.spin && rearUrl === "" ? player.rearInfo() : null
    }
    onSpinningChanged: if (spinning) { faceAnim.stop(); findRear() } else { nextFace.stop(); faceAnim.restart() }
    Connections { target: player; function onCoverChanged() { zen.findRear() } function onTrackChanged() { zen.findRear(); zen.faceUp() } }
    // новая песня — быстро докрутить до лица (вперёд; если только начала поворачиваться — назад) и уже оттуда крутить дальше
    function faceUp() {
        if (!waveOn || !player.spin || !visible || turn === 0) return
        nextFace.to = turn > 25 ? 360 : 0
        nextFace.duration = turn > 25 ? 450 + (360 - turn) * 1.6 : 350
        nextFace.restart()
    }
    NumberAnimation { id: nextFace; target: zen; property: "turn"; easing.type: Easing.InOutCubic; onFinished: zen.turn = 0 }
    FrameAnimation { running: zen.spinning && !nextFace.running; onTriggered: zen.turn = (zen.turn + Math.min(frameTime, 0.05) * 30) % 360 }
    NumberAnimation { id: faceAnim; target: zen; property: "turn"; to: zen.turn > 180 ? 360 : 0; duration: 900; easing.type: Easing.InOutCubic }
    Item {
        id: coverBox
        opacity: zen.vizFull || zen.clipOn ? 0 : 1
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 400 } }
        // новый вид: обложка — конверт, из него вбок выглядывает пластинка; место под неё занято и на паузе
        // Место под обложку с пластинкой одно на все виды (обложка, пластинка, спрятана, клип): ничего не растёт и текст не переносится,
        // при переключении едет только пластинка (просьба юзера: «просто много действий»)
        readonly property bool duo: player.fresh && !zen.waveOn && player.title !== ""
        readonly property bool peel: duo && !player.discZen          // обложка-конверт
        readonly property bool bare: duo && player.discZen           // одна пластинка, без конверта
        property real gone: bare ? 1 : 0                             // насколько растаял конверт
        Behavior on gone { NumberAnimation { duration: zen.moveMs; easing.type: Easing.InOutCubic } }
        property real aside: duo && !player.discOut ? 0.15 : 0       // пластинка спрятана — конверт посередине места
        Behavior on aside { NumberAnimation { duration: zen.moveMs; easing.type: Easing.InOutCubic } }
        readonly property real placeX: x - side * aside
        readonly property real placeW: side * (1 + over)
        readonly property real overTo: duo ? 0.30 : 0
        property real over: overTo
        Behavior on over { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }
        readonly property real fit: 1 - overTo * 0.48
        property real base: fit * (zen.solo
            ? Math.min(zen.height - zen.barH - zen.topInset - 120, zen.width * 0.5)
            : Math.min(zen.height - zen.barH - zen.topInset - 80, zen.width * 0.42))
        // тесно и открыта очередь — обложка тоже чуть меньше, чтобы словам осталось хотя бы две трети их места
        readonly property real room: Math.max(1, zen.width - 48 - base * (1 + over) - 64 - 56)        // ширина слов без очереди
        readonly property real cut: Math.min(base * 0.35, Math.max(0, 340 - room * 0.35))
        readonly property real side: base - cut * zen.rightInset / 360 * (1 - mid)
        width: side
        height: side
        // коробка: лицо/оборот и два торца; каждая грань — плоскость, вынесенная от середины на off и повёрнутая на a
        property real thick: zen.waveOn && player.spin ? side * 0.05 : 0
        Behavior on thick { NumberAnimation { duration: 500; easing.type: Easing.InOutCubic } }
        property real corner: (thick > 0 ? 3 : 14) * player.roundCover
        readonly property real eye: side * 3           // откуда смотрим — перспектива одинаковая в любом окне
        function side3d(a, off, w) {
            var r = a * Math.PI / 180, c = Math.cos(r), s = Math.sin(r) / eye, hx = w / 2, hy = height / 2
            var w0 = 1 - off * c / eye - s * hx
            return Qt.matrix4x4(c + hx * s, 0, 0, off * Math.sin(r) - c * hx + hx * w0,
                                hy * s, 1, 0, hy * w0 - hy,
                                0, 0, 1, 0,
                                s, 0, 0, w0)
        }
        // Обложка посередине (без текста) уезжает влево ровно вместе с очередью. Сдвиг — мимо Behavior, иначе она плетётся позади
        property real home: zen.solo ? (zen.width - side * (1 + overTo)) / 2 : 48
        property real mid: zen.solo ? 1 : 0
        x: home - zen.rightInset / 2 * mid + side * aside
        y: (zen.height - zen.barH - side) / 2 + (zen.solo ? 10 : 0) + zen.topInset / 2
        Behavior on home { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }
        Behavior on mid { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }
        Behavior on base { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }

        Platter {
            id: peek
            objectName: "zenPlatter"
            property real out: 0
            readonly property real want: !player.discOut ? 0 : coverBox.bare ? 0.15 : coverBox.peel && zen.visible ? (player.paused || player.ended ? 0.09 : 0.30) : 0
            onWantChanged: if (!flip.running) { slide.to = want; slide.restart() }
            NumberAnimation { id: slide; target: peek; property: "out"; duration: zen.moveMs; easing.type: Easing.InOutCubic }
            SequentialAnimation {      // другой альбом: пластинка заезжает, конверт меняется, выезжает новая
                id: flip
                NumberAnimation { target: peek; property: "out"; to: 0; duration: 420; easing.type: Easing.InCubic }
                ScriptAction { script: peek.source = player.coverUrl }
                PauseAnimation { duration: 700 }
                NumberAnimation { target: peek; property: "out"; to: peek.want; duration: 900; easing.type: Easing.InOutCubic }
                onStopped: if (Math.abs(peek.out - peek.want) > 0.01) { slide.to = peek.want; slide.restart() }
            }
            Connections { target: player; function onCoverChanged() { if (peek.source.toString() === player.coverUrl) return
                if (peek.visible && peek.source.toString() !== "") { if (coverBox.bare) dip.restart(); else { slide.stop(); flip.restart() } } else peek.source = player.coverUrl } }
            property real veil: 1
            SequentialAnimation {      // конверта нет: одна пластинка тает, проступает другая
                id: dip
                NumberAnimation { target: peek; property: "veil"; to: 0; duration: 260; easing.type: Easing.InOutSine }
                ScriptAction { script: peek.source = player.coverUrl }
                PauseAnimation { duration: 160 }
                NumberAnimation { target: peek; property: "veil"; to: 1; duration: 360; easing.type: Easing.InOutSine }
            }
            Component.onCompleted: { source = player.coverUrl; out = want }
            visible: (out > 0.001 || coverBox.gone > 0) && player.coverUrl !== ""
            opacity: (1 - discView.show) * veil
            width: parent.width * 0.955; height: width
            x: (parent.width - width) / 2 + parent.width * out
            anchors.verticalCenter: parent.verticalCenter
            pixels: 1024
            accent: zen.accent
            turned: zen.spin
        }
        Rectangle {
            anchors.fill: parent
            id: face
            opacity: 1 - Math.max(discView.show, player.coverUrl !== "" ? coverBox.gone : 0)
            visible: opacity > 0
            radius: coverBox.corner
            color: Qt.darker(zen.accent, 2.2)
            transform: Matrix4x4 { matrix: coverBox.side3d(zen.rear ? zen.yaw - 180 : zen.yaw, coverBox.thick / 2, coverBox.width) }
            layer.enabled: true
            layer.effect: MultiEffect {
                shadowEnabled: true; shadowBlur: 1.0; shadowOpacity: 0.7
                shadowVerticalOffset: 12; shadowColor: "#000"
            }
            Text { textFormat: Text.PlainText;
                anchors.centerIn: parent
                visible: !player.coverUrl
                text: "♪"
                color: zen.accent
                font.pixelSize: 64; scale: parent.height * 0.4 / 64       // не font.pixelSize от размера: рывок, см. Pic в HomeView
            }
            component Art: Item {        // обложка, обрезанная в квадрат
                property alias source: artImg.source
                property alias status: artImg.status
                anchors.fill: parent
                visible: false
                clip: true
                layer.enabled: true
                layer.mipmap: true
                Image { id: artImg; anchors.fill: parent; fillMode: Image.PreserveAspectCrop; smooth: true; mipmap: true; sourceSize.width: 1600 }
            }
            Art { id: coverNew }
            Art { id: coverOld }
            Item {      // что сейчас на лице: обложка или переход волной от старой к новой
                id: cover
                anchors.fill: parent           // спрятан через hideSource: внутри visible: false эффект перехода не рисуется
                Image { anchors.fill: parent; source: coverNew.source; visible: !swap.running; fillMode: Image.PreserveAspectCrop; clip: true; smooth: true; mipmap: true; sourceSize.width: 1600 }
                ShaderEffect {
                    id: swapFx
                    anchors.fill: parent
                    visible: swap.running
                    fragmentShader: "shaders/swap.frag.qsb"
                    property var from: coverOld
                    property var to: coverNew
                    property real t: 0
                    property real kind: 0
                    property vector4d rnd: Qt.vector4d(0, 1, 0.5, 0.5)
                    property color tint: zen.hot
                }
            }
            ShaderEffectSource { id: coverTex; sourceItem: cover; hideSource: true; visible: false; anchors.fill: parent; mipmap: true }
            NumberAnimation { id: swap; target: swapFx; property: "t"; from: 0; to: 1; duration: 1100; easing.type: Easing.InOutSine; onStopped: coverOld.source = "" }
            Connections {
                target: player
                function onCoverChanged() { face.showCover() }
            }
            Component.onCompleted: coverNew.source = player.coverUrl
            function showCover() {
                var u = player.coverUrl, was = coverNew.source.toString()
                if (u === was) return
                swap.stop()
                if (was !== "" && u !== "" && zen.visible) {
                    coverOld.source = was
                    var g = player.swapKind()                          // случайный, но жанровый (огонь, лёд, кровь…) чаще
                    swapFx.kind = g
                    swap.duration = g > 4 ? 1700 : 1100
                    swapFx.rnd = Qt.vector4d(Math.random() * 2 * Math.PI, 0.9 + Math.random() * 1.6, 0.2 + Math.random() * 0.6, 0.2 + Math.random() * 0.6)
                    swapFx.t = 0
                    coverNew.source = u
                    swap.start()
                } else coverNew.source = u
            }
            Item {      // скан оборота, уложенный в квадрат
                id: rearArt
                anchors.fill: parent
                visible: false
                layer.enabled: zen.rearUrl !== ""
                clip: true
                Rectangle { anchors.fill: parent; color: Qt.darker(zen.accent, 5) }
                Image {
                    id: coverRear
                    readonly property real r: implicitHeight > 0 ? implicitWidth / implicitHeight : 1
                    readonly property bool spread: r > 1.7             // разворот «зад + перед»: зад — левая половина
                    readonly property real spine: !spread && r > 1.24 ? 0.045 : 0        // вкладыш с двумя корешками — их срезать
                    source: zen.rearUrl
                    asynchronous: true
                    mipmap: true
                    sourceSize.height: 1400
                    width: spread ? Math.max(parent.width * 2, parent.height * r) : r > 1.1 ? parent.width / (1 - 2 * spine) : Math.max(parent.width, parent.height * r)
                    height: width / r
                    x: spread ? 0 : (parent.width - width) / 2
                    y: (parent.height - height) / 2
                }
            }
            Rectangle { id: coverMask; anchors.fill: parent; radius: coverBox.corner; visible: false; layer.enabled: true }
            MultiEffect {
                anchors.fill: parent
                source: zen.rear && coverRear.status === Image.Ready ? rearArt : coverTex      // нет скана оборота — та же обложка
                maskEnabled: true
                maskSource: coverMask
                maskThresholdMin: 0.5; maskSpreadAtMin: 1       // без этого край маски рубленый: угол выглядел гранёным
                visible: !!player.coverUrl
                autoPaddingEnabled: false        // размытие не вылезает за края
                blurEnabled: rearCard.visible
                blur: 1; blurMax: 64
                brightness: rearCard.visible ? -0.12 : 0
            }
            Rectangle {     // оборот без скана: размытая обложка и песни альбома, текущая подсвечена
                id: rearCard
                anchors.fill: parent
                visible: zen.rear && coverRear.status !== Image.Ready && !!zen.rearInfo
                radius: coverBox.corner
                color: "#b0000000"
                readonly property var songs: zen.rearInfo ? zen.rearInfo.songs : []
                readonly property int cols: songs.length > 16 ? 2 : 1
                readonly property int rows: Math.max(1, Math.ceil(songs.length / cols))
                readonly property real pad: width * 0.07
                readonly property real rowH: Math.min((height - pad * 2 - rearHead.height - rearFoot.height - pad * 0.9) / rows, height * 0.062)
                Column {
                    id: rearHead
                    x: rearCard.pad; y: rearCard.pad; width: parent.width - rearCard.pad * 2
                    spacing: 4
                    Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: zen.rearInfo ? zen.rearInfo.album : ""; color: "#ffffff"
                        font.family: zen.fontName; font.bold: true; font.pixelSize: rearCard.height * 0.048 }
                    Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: zen.rearInfo ? zen.rearInfo.artist : ""; color: zen.hot
                        font.family: zen.fontName; font.pixelSize: rearCard.height * 0.030 }
                }
                Repeater {
                    model: rearCard.songs
                    Item {
                        required property int index
                        required property var modelData
                        readonly property real colW: (rearCard.width - rearCard.pad * (rearCard.cols + 1)) / rearCard.cols
                        readonly property real px: Math.min(rearCard.rowH * 0.62, rearCard.height * 0.032)
                        x: rearCard.pad + Math.floor(index / rearCard.rows) * (colW + rearCard.pad)
                        y: rearHead.y + rearHead.height + rearCard.pad * 0.5 + (index % rearCard.rows) * rearCard.rowH
                        width: colW; height: rearCard.rowH
                        Text { textFormat: Text.PlainText; id: rn; width: parent.px * 1.9; anchors.verticalCenter: parent.verticalCenter; text: modelData.cur ? "♪" : modelData.no
                            color: modelData.cur ? zen.hot : "#80ffffff"; font.family: zen.fontName; font.pixelSize: parent.px }
                        Text { textFormat: Text.PlainText; anchors.left: rn.right; anchors.right: rd.left; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
                            elide: Text.ElideRight; text: modelData.title; color: modelData.cur ? zen.hot : "#e8e8f0"
                            font.family: zen.fontName; font.bold: modelData.cur; font.pixelSize: parent.px }
                        Text { textFormat: Text.PlainText; id: rd; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: modelData.time
                            color: modelData.cur ? zen.hot : "#80ffffff"; font.family: zen.fontName; font.pixelSize: parent.px }
                    }
                }
                Text { textFormat: Text.PlainText; id: rearFoot; x: rearCard.pad; anchors.bottom: parent.bottom; anchors.bottomMargin: rearCard.pad
                    text: zen.rearInfo ? zen.rearInfo.foot : ""; color: "#80ffffff"; font.family: zen.fontName; font.pixelSize: rearCard.height * 0.024 }
            }
            Rectangle {     // свет: чем сильнее повёрнута, тем темнее; по лицу проходит блик
                anchors.fill: parent
                radius: coverBox.corner
                visible: coverBox.thick > 0
                readonly property real a: (zen.rear ? zen.yaw - 180 : zen.yaw > 180 ? zen.yaw - 360 : zen.yaw) / 90     // −1..1
                color: Qt.rgba(0, 0, 0, 0.45 * a * a)
                border.width: 1; border.color: "#30ffffff"
                Rectangle {
                    anchors.fill: parent
                    radius: coverBox.corner
                    opacity: Math.max(0, 1 - Math.abs(Math.abs(parent.a) - 0.3) / 0.3)
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: "transparent" }
                        GradientStop { position: face.gloss - 0.15; color: "transparent" }
                        GradientStop { position: face.gloss; color: "#2cffffff" }
                        GradientStop { position: face.gloss + 0.15; color: "transparent" }
                        GradientStop { position: 1; color: "transparent" }
                    }
                }
            }
            readonly property real gloss: Math.max(0.17, Math.min(0.83, 0.5 + (zen.rear ? zen.yaw - 180 : zen.yaw > 180 ? zen.yaw - 360 : zen.yaw) / 90 * 1.1))
        }
        DiscView {
            id: discView
            anchors.fill: parent
            on: zen.waveOn ? player.disc : player.discZen && !player.fresh      // в новом виде это та же пластинка, что выглядывает
            live: zen.visible && !zen.vizFull && !zen.clipOn
            accent: zen.accent
        }
        Repeater {          // торцы с корешком, как у коробки диска
            model: [90, -90]
            Rectangle {
                id: edge
                required property real modelData
                readonly property real a: zen.yaw + modelData
                readonly property real facing: Math.cos(a * Math.PI / 180)
                visible: coverBox.thick > 0.5 && facing * coverBox.eye > coverBox.width / 2
                width: coverBox.thick; height: coverBox.height
                x: (coverBox.width - width) / 2
                antialiasing: true
                transform: Matrix4x4 { matrix: coverBox.side3d(edge.a, coverBox.width / 2, edge.width) }
                readonly property color base: Qt.hsla(zen.accent.hslHue, Math.min(zen.accent.hslSaturation, 0.5), 0.10 + 0.13 * facing, 1)
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: Qt.lighter(edge.base, 1.7) }
                    GradientStop { position: 0.12; color: edge.base }
                    GradientStop { position: 0.88; color: edge.base }
                    GradientStop { position: 1; color: Qt.lighter(edge.base, 1.7) }
                }
                Text { textFormat: Text.PlainText;
                    anchors.centerIn: parent
                    width: edge.height * 0.88
                    rotation: 90
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    text: player.artist + (player.album ? "  —  " + player.album : "")
                    color: "#e0ffffff"
                    font.family: zen.fontName; font.bold: true; font.pixelSize: Math.max(8, edge.width * 0.5)
                }
            }
        }
    }

    MouseArea {       // нажал на обложку или пластинку — диск прячется в конверт, ещё раз — выезжает
        objectName: "discTap"
        enabled: coverBox.peel && !player.clip.on
        visible: enabled
        x: coverBox.x; y: coverBox.y
        width: coverBox.width * (1 + peek.out); height: coverBox.height
        cursorShape: Qt.PointingHandCursor
        onClicked: player.setLook("disc", player.discOut ? "in" : "out")
    }

    // ---------- клип вместо обложки ----------
    readonly property bool clipOn: clipLoader.item !== null && clipLoader.item.ready
    Loader {
        id: clipLoader
        objectName: "clipLoader"
        active: player.clip.on && zen.visible
        source: "ClipView.qml"
        readonly property bool full: player.clip.isFull
        readonly property real room: zen.height - zen.barH - zen.topInset - 100
        readonly property real aspect: item ? item.aspect : 16 / 9
        width: full ? zen.width : zen.solo ? Math.min(zen.width - 160 - zen.rightInset * 0.8, room * aspect) : Math.min(coverBox.placeW, room * aspect)
        height: full ? zen.height : width / aspect
        x: full ? 0 : zen.solo ? (zen.width - zen.rightInset - width) / 2 : 48
        y: full ? 0 : zen.topInset + 20 + (zen.height - zen.barH - zen.topInset - 20 - height) / 2
        opacity: zen.clipOn ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 400 } }
        onLoaded: { item.corner = Qt.binding(function () { return 14 * player.roundCover }); item.full = Qt.binding(function () { return clipLoader.full }) }
        onStatusChanged: if (status === Loader.Error) player.clip.broken(qsTr("нет QtMultimedia"))
        Connections { target: clipLoader.item; ignoreUnknownSignals: true; function onFailed(why) { player.clip.broken(why) } }
    }

    // ---------- текст ----------
    Item {
        id: lyrBox; objectName: "lyrBox"
        anchors.left: coverBox.right
        anchors.leftMargin: 64 + coverBox.side * (coverBox.over - coverBox.aside)
        anchors.right: parent.right
        readonly property real full: coverBox.room                       // ширина без очереди
        readonly property bool smooth: full - 340 + coverBox.cut >= full * 0.5
        readonly property real wide: smooth ? full : width               // на неё строки разложены; сама колонка может быть уже
        anchors.rightMargin: smooth ? 56 + zen.rightInset * 340 / 360 : zen.lyrInset ? zen.lyrInset + 36 : 56
        anchors.top: parent.top
        anchors.topMargin: zen.topInset
        anchors.bottom: parent.bottom
        anchors.bottomMargin: zen.barH + (zen.specShown ? spec.height + 16 : 0)
        Behavior on anchors.bottomMargin { NumberAnimation { duration: 400; easing.type: Easing.OutCubic } }
        opacity: zen.solo || zen.vizFull ? 0 : 1
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 400 } }

        // Слово шире колонки (узко, открыта очередь) обрезалось бы с обеих сторон: Такая строка — помельче, но чтобы ещё читалась;
        // слово-великан, которому и этого мало, переносится посередине (Text.Wrap).
        FontMetrics { id: lyrFm; font.family: zen.lyrFont; font.weight: Font.ExtraBold; font.pixelSize: 40 }
        function fitted(text, px, room, big) {
            var w = 0, words = text.split(/\s+/)
            for (var i = 0; i < words.length; i++) if (big || words[i].length > 6) w = Math.max(w, lyrFm.advanceWidth(words[i]))
            return w > 0 && room > 0 ? Math.min(px, Math.max(big ? 20 : 14, Math.floor((room - 16) * 40 / w))) : px
        }

        ListView {
            id: lv
            objectName: "lyricsView"
            opacity: zen.lyrFade
            anchors.fill: parent
            anchors.leftMargin: -pad; anchors.rightMargin: -pad        // место для свечения: иначе край обрезал бы его
            readonly property real pad: 36
            clip: true
            model: zen.visible ? player.lines : []        // спрятанные строки не строить: из-за них песня включалась рывком
            spacing: 14
            interactive: !player.synced
            // count: строки строятся при открытии zen, и без пересчёта список остался бы в начале песни до следующей строки
            currentIndex: player.synced && count > 0 ? Math.max(player.line, 0) : -1
            onCountChanged: if (count > 0 && player.synced) Qt.callLater(function() { if (lv.currentIndex > 0) lv.positionViewAtIndex(lv.currentIndex, ListView.SnapPosition) })
            highlightFollowsCurrentItem: true
            highlightRangeMode: player.synced ? ListView.StrictlyEnforceRange : ListView.NoHighlightRange
            preferredHighlightBegin: height * 0.36
            preferredHighlightEnd: height * 0.36 + 10
            highlightMoveDuration: 420
            highlightMoveVelocity: -1
            highlightResizeDuration: 0
            topMargin: player.synced ? 0 : 16
            bottomMargin: 40
            boundsBehavior: Flickable.StopAtBounds
            cacheBuffer: 2000

            delegate: Item {
                id: row
                required property int index
                required property string modelData
                readonly property bool cur: player.synced && index === player.line
                readonly property bool waiting: player.synced && player.line < 0 && index === 0
                readonly property int dist: Math.abs(index - Math.max(player.line, 0))
                width: ListView.view.width
                readonly property real fit: Math.min(1, lyrBox.width / Math.max(1, txt.contentWidth))      // насколько сжать, чтобы влезла
                height: txt.implicitHeight * fit
                // гаснет к верхнему и нижнему краю (16 % высоты); без времени строк — просто текст сверху вниз
                readonly property real edge: {
                    if (!player.synced) return 1
                    var v = ListView.view, top = y - v.contentY, mid = top + height / 2, band = v.height * 0.16
                    return Math.max(0, Math.min(1, mid / band, (v.height - mid) / band))
                }

                MouseArea {     // клик по строке — перемотка туда
                    id: rowMouse
                    objectName: "lyrRow" + row.index
                    // только сами слова: пустое место рядом и почти погасшие строки у краёв не перематывают
                    x: lv.pad + (player.look.align === "center" ? Math.max(-8, (lyrBox.width - width) / 2) : -8); width: Math.min(txt.contentWidth * row.fit + 24, lyrBox.width + 8); height: parent.height
                    enabled: player.synced && !player.tap && row.edge > 0.45
                    hoverEnabled: true
                    cursorShape: player.synced ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: player.seekLine(row.index)
                }

                // свечение: те же слова, но видны только спетые, и размыты; лежит под самими словами
                Loader {
                    active: row.cur && player.look.glow !== "off"
                    x: txt.x; width: txt.width; height: txt.height
                    scale: row.fit; transformOrigin: txt.transformOrigin
                    opacity: txt.opacity
                    sourceComponent: Text {
                        id: glow
                        objectName: "lyrGlow"
                        readonly property bool bright: player.look.glow === "bright"
                        wrapMode: Text.Wrap
                        horizontalAlignment: txt.horizontalAlignment
                        font: txt.font
                        textFormat: Text.StyledText
                        text: "<font color='" + zen.sung + "'>" + zen.esc(row.modelData.substring(0, player.sung)) + "</font>"
                              + "<font color='#00000000'>" + zen.esc(row.modelData.substring(player.sung)) + "</font>"
                        layer.enabled: true
                        layer.effect: MultiEffect {
                            blurEnabled: true; blur: 1; blurMax: glow.bright ? 28 : 16; blurMultiplier: 0
                            brightness: glow.bright ? 0.15 : 0.05; saturation: glow.bright ? 0.3 : 0
                            opacity: glow.bright ? 0.85 : 0.5
                        }
                    }
                }

                Text {
                    id: txt
                    readonly property bool mid: player.look.align === "center"
                    x: lv.pad + (mid ? (lyrBox.width - width) / 2 : 0); width: lyrBox.wide
                    scale: row.fit; transformOrigin: mid ? Item.Top : Item.TopLeft
                    wrapMode: Text.Wrap
                    horizontalAlignment: player.look.align === "center" ? Text.AlignHCenter : Text.AlignLeft
                    font.family: zen.lyrFont
                    font.weight: row.cur ? Font.ExtraBold : Font.Normal
                    font.pixelSize: lyrBox.fitted(row.modelData, (row.cur ? Math.min(zen.height * 0.058, 54) : Math.min(zen.height * 0.03, 28)) * player.look.wsize, txt.width, row.cur)
                    Behavior on font.pixelSize { NumberAnimation { duration: 380; easing.type: Easing.OutCubic } }
                    textFormat: row.cur ? Text.StyledText : Text.PlainText
                    text: row.cur
                          ? "<font color='" + zen.sung + "'>" + zen.esc(row.modelData.substring(0, player.sung)) + "</font>"
                            + "<font color='" + zen.unsung + "'>" + zen.esc(row.modelData.substring(player.sung)) + "</font>"
                          : row.modelData
                    // спетые строки тёмные, ближайшие следующие светлее, дальние гаснут
                    readonly property bool past: player.synced && row.index < player.line
                    color: !player.synced ? "#d8d4e0"
                           : player.fresh ? "#f4f1fa"          // фон яркий: строки белые, дальние гаснут прозрачностью
                           : rowMouse.containsMouse && !row.cur ? "#e8e4f0"
                           : past ? "#5d5a66"
                           : row.dist <= 2 ? "#9a96a6" : "#6a6676"
                    Behavior on color { ColorAnimation { duration: 380 } }
                    opacity: row.edge * (!player.synced ? 0.85
                             : row.cur ? 1
                             : rowMouse.containsMouse ? 0.95
                             : row.waiting ? 0.7
                             : past ? Math.max(0.2, 0.6 - 0.08 * row.dist)
                             : Math.max(0.3, 0.9 - 0.12 * row.dist))
                    Behavior on opacity { NumberAnimation { duration: 380 } }
                }
            }
        }
    }

    component Chip: Rectangle {
        id: chip
        property string label
        property bool on: false
        property bool solid: false        // поверх картинки — с тёмной подложкой
        signal clicked
        width: chipText.implicitWidth + 24; height: 30; radius: 15 * player.roundBtn
        // всё от цвета песни: выбранная — сама этим цветом, остальные — тёмный его оттенок
        color: on ? Qt.alpha(chipMouse.containsMouse ? zen.btnOnHi : zen.btnOn, solid ? 0.95 : 0.85) : solid ? Qt.alpha(chipMouse.containsMouse ? zen.btnHi : zen.btn, 0.88) : Qt.alpha(zen.btnText, chipMouse.containsMouse ? 0.24 : 0.12)
        border.color: Qt.alpha(zen.btnText, on ? 0.45 : 0.16)
        Behavior on color { ColorAnimation { duration: 160 } }
        Text { textFormat: Text.PlainText; id: chipText; anchors.centerIn: parent; text: chip.label; color: chip.on || chipMouse.containsMouse ? "#ffffff" : zen.btnText; font.family: zen.fontName; font.pixelSize: 13 }
        MouseArea { id: chipMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: chip.clicked() }
    }
    HoverHandler { id: zenHover }
    Swipe { z: 2; anchors.fill: parent; enabled: !player.tap && player.title !== ""; onGoLeft: player.next(); onGoRight: player.prev() }
    // щипок: развести — клип или визуализатор на всё окно, свести — обратно, ещё раз — закрыть zen
    PinchHandler {
        target: null
        property bool done: false
        onActiveChanged: done = false
        onActiveScaleChanged: {
            if (!active || done || (activeScale < 1.25 && activeScale > 0.8)) return
            done = true
            var open = activeScale > 1
            if (open === zen.vizFull) return
            if (player.clip.on) { if (open || player.clip.isFull) player.clip.toggleFull(); else player.setPage("library") }
            else if (player.view === "viz" && (open || zen.vizFull)) player.toggleVizFull()
            else if (!open) player.setPage("library")
        }
    }
    property Item rowHost: zen           // нижняя панель окна: ряд кнопок живёт в ней
    property point stirAt
    function stir(p) {                   // мышь над окном; приходит и без движения — смотреть на само место
        if (Math.abs(p.x - stirAt.x) + Math.abs(p.y - stirAt.y) < 2) return
        stirAt = p
        // ряд виден, только пока мышь рядом с ним; снизу запас маленький — там кнопки плеера
        var q = viewRow.mapFromItem(null, p.x, p.y)
        awake = q.x > -60 && q.x < viewRow.width + 48 && q.y > -60 && q.y < viewRow.height + 10
        if (awake) sleepy.restart()
    }
    function calm() { awake = false }    // мышь ушла из окна
    onVizFullChanged: sleepy.restart()
    readonly property real rowRoom: viewRow.opacity > 0 ? viewRow.width + 24 : 0        // сколько места справа занимает ряд кнопок
    property bool awake: false            // мышь рядом с рядом
    Timer { id: sleepy; interval: 2500; onTriggered: if (zen.vizFull) zen.awake = false }        // на всё окно мешает и под стоящей мышью
    Row {     // что показывать; видно, пока мышь рядом
        id: viewRow
        objectName: "viewRow"
        parent: zen.rowHost
        // справа над кнопками плеера: ни обложку, ни слова не закрывает; в «только визуализатор» панель низкая — тогда над ней
        anchors.right: parent.right
        anchors.rightMargin: 48
        y: parent.height > 130 ? 16 : -38
        spacing: 8
        z: 3
        opacity: zen.awake && player.page === "zen" && !player.tap && player.title !== "" ? 1 : 0
        visible: player.page === "zen"        // спрятанный ряд прозрачный, а не невидимый: по его ширине узнаём, рядом ли мышь
        enabled: zen.awake
        Behavior on opacity { NumberAnimation { duration: 250 } }
        Repeater {
            model: [[qsTr("Фон по жанру"), "scene"], [qsTr("Спектр"), "spectrum"], [qsTr("Визуализатор"), "viz"], [qsTr("Волна"), "wave"], [qsTr("Ничего"), "off"]]
            Chip { required property var modelData; solid: true
                visible: !player.clip.isFull && (modelData[1] !== "scene" || player.sceneKind !== "")        // у песни нет своего фона — нечего и предлагать
                label: modelData[0]; on: player.view === modelData[1] || (modelData[1] === "spectrum" && player.view === "scene" && player.sceneKind === ""); onClicked: player.setView(modelData[1]) }
        }
        // клип на всё окно закрывает и фон, и волну: остаётся только «Свернуть клип»
        Item { width: 6; height: 1; visible: !player.clip.isFull && (player.clip.on || player.view === "viz" || player.view === "wave") }
        Chip { solid: true; visible: player.view === "viz" && !player.clip.isFull; label: qsTr("Другой эффект"); onClicked: player.vizStep(1) }
        // в узком окне ряд накрыл бы название: там выключают в настройках
        Chip { solid: true; visible: player.view === "viz" && !player.clip.isFull && viewRow.parent.width >= 1100; label: qsTr("Больше не показывать"); onClicked: player.vizBan() }
        Chip { solid: true; visible: player.view === "viz" || player.clip.on; label: !zen.vizFull ? qsTr("На всё окно") : player.clip.on ? qsTr("Свернуть клип") : qsTr("Вернуть обложку"); onClicked: player.clip.on ? player.clip.toggleFull() : player.toggleVizFull() }
        Chip { solid: true; visible: player.view === "wave" && !player.clip.isFull; label: qsTr("Другая волна"); onClicked: player.waveStep(1) }
    }
    Rectangle {     // подложка под кнопками текста: строки песни проезжают под ними и не просвечивают
        anchors.fill: wordsRow
        anchors.margins: -5
        radius: 20 * player.roundBtn
        z: 3
        visible: wordsRow.visible
        opacity: wordsRow.opacity
        color: zen.btn
        border.color: Qt.alpha(zen.btnText, 0.18)
        MouseArea { anchors.fill: parent }       // щель между кнопками — не клик по строке
    }
    Row {     // как подсвечивать текст; видно, когда мышь справа сверху
        id: wordsRow
        anchors.right: parent.right
        anchors.rightMargin: 24 + zen.rightInset
        anchors.top: parent.top
        anchors.topMargin: 18 + zen.topInset
        spacing: 8
        objectName: "wordsRow"
        z: 3
        opacity: lyrBox.visible && !player.tap && zenHover.hovered && zenHover.point.position.x > lyrBox.x && zenHover.point.position.y < 140 ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        Chip { label: qsTr("Буквы"); on: player.letters; visible: player.synced; onClicked: if (!player.letters) player.toggleLetters() }
        Chip { label: qsTr("Строка"); on: !player.letters; visible: player.synced; onClicked: if (player.letters) player.toggleLetters() }
        Chip { label: qsTr("Отметить самому"); onClicked: player.tapStart() }
    }
    Row {     // обычный zen: обложка, диск или клип; видно, когда мышь над обложкой (или над клипом: он другого размера)
        id: coverRow
        objectName: "coverRow"
        readonly property Item box: zen.clipOn ? clipLoader : coverBox
        readonly property real boxX: zen.clipOn ? clipLoader.x : coverBox.placeX
        readonly property real boxW: zen.clipOn ? clipLoader.width : coverBox.placeW
        x: boxX + (boxW - width) / 2
        y: box.y - height - 8
        spacing: 8
        readonly property point at: zenHover.point.position
        opacity: !zen.waveOn && !zen.vizFull && !player.tap && player.title !== "" && zenHover.hovered && at.y < box.y + box.height
                 && at.x > boxX && at.x < boxX + boxW ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        Chip { solid: true; visible: !player.clip.on; label: qsTr("Обложка"); on: !player.discZen && !player.clip.on; onClicked: { player.clip.turnOff(); player.setDiscZen(false) } }
        Chip { solid: true; visible: !player.clip.on; label: player.vinyl ? qsTr("Пластинка") : qsTr("Диск"); on: player.discZen && !player.clip.on; onClicked: { player.clip.turnOff(); player.setDiscZen(true) } }
        Chip { solid: true; visible: player.clip.can; label: player.clip.label; on: player.clip.on; onClicked: player.clip.on || player.clip.busy ? player.clip.turnOff() : player.clip.turnOn() }
    }
    Row {     // какая волна; видно, когда мышь сверху
        objectName: "waveRow"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.horizontalCenterOffset: -zen.rightInset / 2
        anchors.top: parent.top
        anchors.topMargin: 18 + zen.topInset
        spacing: 8
        opacity: zen.waveOn && !zen.vizFull && !player.tap && zenHover.hovered && zenHover.point.position.y < 140 ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        Repeater {
            model: [qsTr("Лепестки"), qsTr("Пучок"), qsTr("Три линии")]
            Chip { required property int index; required property string modelData
                label: modelData; on: player.waveKind === index; onClicked: player.setWave(index) }
        }
        // коробку и диск клип закрывает — вместо них кнопка самого клипа
        Chip { visible: !player.clip.on; label: qsTr("Коробка"); on: player.spin; onClicked: player.setSpin(player.spin ? 0 : 1) }
        Chip { visible: !player.clip.on; label: player.vinyl ? qsTr("Пластинка") : qsTr("Диск"); on: player.disc; onClicked: player.setSpin(player.disc ? 0 : 2) }
        Chip { visible: player.clip.can; label: player.clip.label; on: player.clip.on; onClicked: player.clip.on || player.clip.busy ? player.clip.turnOff() : player.clip.turnOn() }
    }
    Rectangle {     // подсказка разметки руками
        visible: player.tap
        anchors.horizontalCenter: lyrBox.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 18 + zen.topInset
        width: tapText.implicitWidth + 36; height: 40; radius: 20 * player.roundBtn
        color: "#d0101018"
        border.color: Qt.alpha(zen.hot, 0.6)
        Text { textFormat: Text.PlainText;
            id: tapText
            anchors.centerIn: parent
            text: qsTr("Пробел — началась следующая строка (") + (player.line + 1) + "/" + player.lines.length + qsTr(")   ·   Backspace — назад   ·   P — пауза   ·   Esc — отмена")
            color: "#ececf4"; font.family: zen.fontName; font.pixelSize: 14
        }
    }

    Text { textFormat: Text.PlainText;     // ищу текст (надпись «инструментал» убрана по просьбе)
        x: coverBox.placeX + (coverBox.placeW - width) / 2
        anchors.top: coverBox.bottom
        anchors.topMargin: 18
        visible: zen.solo && player.title !== ""
        text: player.lyrState === "loading" && !zen.vizFull && !zen.waveOn ? qsTr("ищу текст…") : ""
        color: "#8888a0"
        font.family: zen.fontName
        font.pixelSize: 16
    }
}
