import Quickshell
import Quickshell.Io
import QtQuick

QtObject {
    id: controller

    property string recordingMode: ""
    readonly property bool isRecording: recordingMode !== ""

    function setRecording(mode: string): void {
        controller.recordingMode = mode;
    }

    function stop(): void {
        if (!controller.isRecording || stopRecordingProc.running) return;
        stopRecordingProc.running = true;
    }

    property Process stopRecordingProc: Process {
        id: stopRecordingProc
        command: controller.recordingMode === "mic" ? ["niri-record-mic"] : ["niri-record"]
    }
}
