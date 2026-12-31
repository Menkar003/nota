import QtQuick
import QtQuick.Shapes

// значок очереди: три полоски и что-то сбоку. note — сама очередь, next — следующей, end — в конец; shuffle — перемешать, repeat — повтор, up / down — нравится / не нравится
Item {
    id: ic
    property string kind: "note"
    property color color: "#ffffff"
    property bool full: false      // закрасить: нажато
    readonly property string path: ({
        "guitar": "M9.2,5.6 C7.8,4.2 5.6,4.4 4.9,6 C4.5,7 4,7.4 3,7.7 C0.8,8.4 0.4,11.4 2.4,13.4 C4.5,15.5 7.6,15.2 8.3,13 C8.6,12 9,11.5 10,11.1 C11.6,10.4 11.8,8.2 10.4,6.8 M6.2,9.8 L14.2,1.8 M13,0.8 L16.4,4.2",      // гитара: табы
        "clock": "M9,1 A7,7 0 1 1 8.99,1 Z M9,4.4 L9,8.2 L11.6,9.8",
        "home": "M1.6,8.4 L9,1.8 L16.4,8.4 M3.8,6.8 L3.8,14.6 L14.2,14.6 L14.2,6.8",
        "disc": "M9,1 A7,7 0 1 1 8.99,1 Z M9,6.2 A1.8,1.8 0 1 1 8.99,6.2 Z",
        "tube": "M9,1 A7,7 0 1 1 8.99,1 Z M7.3,5.2 L11.9,8 L7.3,10.8 Z",
        "shelf": "M2.6,1.8 L2.6,14.2 M7,1.8 L7,14.2 M10.8,2.4 L15.2,13.8",
        "heart": "M9,14.4 C4,10.8 1.4,8.4 1.4,5.4 C1.4,1.4 6.8,0.6 9,4.2 C11.2,0.6 16.6,1.4 16.6,5.4 C16.6,8.4 14,10.8 9,14.4 Z",
        "x": "M4.5,3.5 L13.5,12.5 M13.5,3.5 L4.5,12.5",
        "shuffle": "M1,3 L4,3 C9,3 9,13 14,13 L17,13 M1,13 L4,13 C9,13 9,3 14,3 L17,3 M14.4,0.4 L17,3 L14.4,5.6 M14.4,10.4 L17,13 L14.4,15.6",
        "repeat": "M14.4,0.4 L17,3 L14.4,5.6 M17,3 L4.5,3 C2.5,3 1.4,4.2 1.4,6 L1.4,7 M3.6,10.4 L1,13 L3.6,15.6 M1,13 L13.5,13 C15.5,13 16.6,11.8 16.6,10 L16.6,9",
        "down": "M6,2 L6,8.6 L8.8,14.6 C10.4,14.8 11,13.8 10.8,12.6 L10.4,10 L15,10 C16.4,10 17.1,9 16.8,7.8 L15.7,3.6 C15.4,2.5 14.8,2 13.7,2 Z M1.4,2 L3.4,2 L3.4,8.6 L1.4,8.6 Z",
        "up": "M6,14.6 L6,8 L8.8,2 C10.4,1.8 11,2.8 10.8,4 L10.4,6.6 L15,6.6 C16.4,6.6 17.1,7.6 16.8,8.8 L15.7,13 C15.4,14.1 14.8,14.6 13.7,14.6 Z M1.4,14.6 L3.4,14.6 L3.4,8 L1.4,8 Z"
    })[kind] || ""
    width: 18; height: 16
    Repeater {
        model: ic.path !== "" ? 0 : 3
        Rectangle {
            required property int index
            x: ic.kind === "next" && index === 0 ? 8 : 1
            y: 2 + index * 5
            width: ic.kind === "next" && index === 0 ? 8 : ic.kind !== "next" && index === 2 ? 7 : 15
            height: 2; radius: 1
            color: ic.color
        }
    }
    Loader {
        anchors.fill: parent
        active: ic.path !== ""
        sourceComponent: Shape {
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: ic.color; strokeWidth: 1.8; fillColor: ic.full ? ic.color : "transparent"; capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                PathSvg { path: ic.path }
            }
        }
    }
    Text { textFormat: Text.PlainText; visible: ic.kind === "next"; x: 0; y: -4; text: "▸"; color: ic.color; font.pixelSize: 12 }
    Text { textFormat: Text.PlainText; visible: ic.kind === "note"; x: 10; y: 4; text: "♪"; color: ic.color; font.pixelSize: 13 }
    Rectangle { visible: ic.kind === "end"; x: 10; y: 12; width: 8; height: 2; radius: 1; color: ic.color }
    Rectangle { visible: ic.kind === "end"; x: 13; y: 9; width: 2; height: 8; radius: 1; color: ic.color }
}
