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
    signal failed(string why)
    function sync() {
        var want = player.position * 1000, d = want - mp.position
        if (player.paused) {
            if (mp.playbackState !== MediaPlayer.PausedState) mp.pause()
            if (Math.abs(d) > 300) mp.setPosition(want)
            return
        }
        if (want > mp.duration - 100 && mp.duration > 0) return          // видео короче звука: последний кадр
        if (mp.playbackState !== MediaPlayer.PlayingState) mp.play()
        if (Math.abs(d) > 500) {
            if (Date.now() - jumped < 1200) return                       // прошлый прыжок ещё доезжает
            jumped = Date.now()
            mp.playbackRate = 1
            mp.setPosition(want + 80)
        } else mp.playbackRate = Math.abs(d) < 40 ? 1 : 1 + Math.max(-0.08, Math.min(0.08, d / 2500))
    }
    MediaPlayer {
        id: mp
        source: player.clip.url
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
