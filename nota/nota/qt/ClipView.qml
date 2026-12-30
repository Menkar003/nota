import QtQuick
import QtMultimedia

// Картинка клипа. Звук играет сама нота (mpv), видео подстраивается под неё: чуть быстрее или медленнее, а при большой разнице — прыжком.
Item {
    id: cv
    property real corner: 0
    property bool full: false
    readonly property bool ready: out.sourceRect.width > 0 && mp.position > 0
    readonly property real aspect: out.sourceRect.height > 0 ? out.sourceRect.width / out.sourceRect.height : 16 / 9
    property real jumped: 0
    property real target: 0
    property bool landing: false          // прыгнули, кадра оттуда ещё не было
    property real lag: 250                // сколько занимает прыжок: замеряется по прошлому
    signal failed(string why)
    function sync() {
        var want = player.position * 1000, d = want - mp.position
        if (mp.mediaStatus === MediaPlayer.NoMedia || mp.mediaStatus === MediaPlayer.LoadingMedia) return
        if (player.paused) {
            landing = false; hold.stop()
            if (mp.playbackState !== MediaPlayer.PausedState) mp.pause()
            if (Math.abs(d) > 300 && Date.now() - jumped > 1200) { jumped = Date.now(); mp.setPosition(want) }
            return
        }
        if (want > mp.duration - 100 && mp.duration > 0) return          // видео короче звука: последний кадр
        if (landing) {
            if (mp.position <= target + 20 && Date.now() - jumped < 8000) return
            landing = false
            lag = Math.max(50, Math.min(4000, lag + d))
        }
        if (hold.running) return
        if (d < -120 && d > -4000) { mp.pause(); hold.interval = -d; hold.start(); return }      // картинка впереди — подождать звук
        if (mp.playbackState !== MediaPlayer.PlayingState) mp.play()
        if (Math.abs(d) > 500) {
            jumped = Date.now(); landing = true
            mp.playbackRate = 1
            target = Math.max(0, want + lag)
            mp.setPosition(target)
        } else mp.playbackRate = Math.abs(d) < 40 ? 1 : 1 + Math.max(-0.08, Math.min(0.08, d / 2500))
    }
    Timer { id: hold; onTriggered: if (!player.paused) mp.play() }
    MediaPlayer {
        id: mp
        source: player.clip.url
        onSourceChanged: { cv.landing = false; hold.stop() }
        videoOutput: out
        onErrorOccurred: (e, s) => cv.failed(s)
        onMediaStatusChanged: if (mediaStatus === MediaPlayer.LoadedMedia) cv.sync()
    }
    Timer { interval: 200; repeat: true; running: true; onTriggered: cv.sync() }
    Rectangle { anchors.fill: parent; color: "#000000"; visible: cv.full }
    VideoOutput {
        id: out
        anchors.fill: parent
        fillMode: VideoOutput.PreserveAspectFit
        layer.enabled: cv.corner > 0 && !cv.full
        layer.effect: ShaderEffect {
            fragmentShader: "shaders/corners.frag.qsb"
            property var source
            property real radius: cv.corner
            property size res: Qt.size(width, height)
        }
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: player.clip.toggleFull() }
}
