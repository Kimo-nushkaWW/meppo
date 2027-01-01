import QtQuick
import Quickshell

Column {
    id: root
    property string source: ""
    property var theme: ({})
    property bool compact: false
    signal copyRequested(string text)
    spacing: 7

    function esc(value) {
        return String(value || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
    }

    function inline(value) {
        let text = esc(value)
        const tick = String.fromCharCode(96)
        const tickPattern = new RegExp(tick + "([^" + tick + "]+)" + tick, "g")
        text = text.replace(tickPattern, "<font face='monospace' color='" + root.theme.secondary + "'>$1</font>")
        text = text.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
        text = text.replace(/\*([^*]+)\*/g, "<i>$1</i>")
        text = text.replace(/\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g, "<a href='$2' style='color:" + root.theme.primary + "'>$1</a>")
        return text
    }

    function html(value) {
        const lines = String(value || "").replace(/\r/g, "").split("\n")
        const fence = String.fromCharCode(96).repeat(3)
        let out = ""
        let inCode = false
        let code = []
        let listTag = ""
        function closeList() {
            if (listTag) { out += "</" + listTag + ">"; listTag = "" }
        }
        const plusLines = lines.filter((item) => /^\s*\+/.test(item)).length
        const minusLines = lines.filter((item) => /^\s*-/.test(item)).length
        const diffBlock = lines.some((item) => /^(?:diff --git |index |@@ |\+\+\+ |--- )/.test(item)) || (plusLines > 0 && minusLines > 0)
        for (const line of lines) {
            if (line.startsWith(fence)) {
                closeList()
                if (inCode) {
                    out += "<pre style=\x27font-family: monospace\x27>" + esc(code.join("\n")) + "</pre>"
                    code = []
                    inCode = false
                } else {
                    inCode = true
                }
                continue
            }
            if (inCode) { code.push(line); continue }
            if (!line.trim()) { closeList(); out += "<br>"; continue }
            let match = line.match(/^(#{1,4})\s+(.*)$/)
            if (match) { closeList(); out += "<font size=\x27" + (match[1].length === 1 ? "5" : "4") + "\x27><b>" + inline(match[2]) + "</b></font><br>"; continue }
            if (diffBlock && /^\s*[+-]/.test(line)) {
                closeList()
                const color = /^\s*\+/.test(line) ? root.theme.tertiary : root.theme.error
                out += "<font face=\x27monospace\x27 color=\x27" + color + "\x27>" + esc(line) + "</font><br>"
                continue
            }
            match = line.match(/^\s*[-*+]\s+(.*)$/)
            if (match) { if (listTag !== "ul") { closeList(); out += "<ul>"; listTag = "ul" } out += "<li>" + inline(match[1]) + "</li>"; continue }
            match = line.match(/^\s*(\d+)\.\s+(.*)$/)
            if (match) { if (listTag !== "ol") { closeList(); out += "<ol>"; listTag = "ol" } out += "<li value=\x27" + match[1] + "\x27>" + inline(match[2]) + "</li>"; continue }
            if (/^\s*>/.test(line)) { closeList(); out += "<font color=\x27" + root.theme.muted + "\x27><i>" + inline(line.replace(/^\s*>\s?/, "")) + "</i></font><br>"; continue }
            if (/^\|.*\|$/.test(line)) { closeList(); out += "<font color=\x27" + root.theme.primary + "\x27>" + inline(line) + "</font><br>"; continue }
            closeList()
            out += inline(line) + "<br>"
        }
        if (inCode) out += "<pre style=\x27font-family: monospace\x27>" + esc(code.join("\n")) + "</pre>"
        closeList()
        return out.replace(/(<br>)+$/, "")
    }

    Text {
        width: root.width
        text: root.html(root.source)
        textFormat: Text.RichText
        wrapMode: Text.Wrap
        color: root.theme.foreground
        font.pixelSize: root.compact ? 10 : 11
        onLinkActivated: (link) => Quickshell.execDetached(["xdg-open", link])
    }
}
