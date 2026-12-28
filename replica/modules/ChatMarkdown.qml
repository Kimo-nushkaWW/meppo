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
        let list = false
        const plusLines = lines.filter((item) => /^\s*\+/.test(item)).length
        const minusLines = lines.filter((item) => /^\s*-/.test(item)).length
        const diffBlock = lines.some((item) => /^(?:diff --git |index |@@ |\+\+\+ |--- )/.test(item)) || (plusLines > 0 && minusLines > 0)
        for (const line of lines) {
            if (line.startsWith(fence)) {
                if (inCode) {
                    out += "<pre style='font-family: monospace'>" + esc(code.join("\n")) + "</pre>"
                    code = []
                    inCode = false
                } else {
                    inCode = true
                }
                continue
            }
            if (inCode) { code.push(line); continue }
            if (!line.trim()) { if (list) { out += "</ul>"; list = false } out += "<br>"; continue }
            let match = line.match(/^(#{1,4})\s+(.*)$/)
            if (match) { if (list) { out += "</ul>"; list = false } out += "<font size='" + (match[1].length === 1 ? "5" : "4") + "'><b>" + inline(match[2]) + "</b></font><br>"; continue }
            if (diffBlock && /^\s*[+-]/.test(line)) {
                if (list) { out += "</ul>"; list = false }
                const color = /^\s*\+/.test(line) ? root.theme.tertiary : root.theme.error
                out += "<font face='monospace' color='" + color + "'>" + esc(line) + "</font><br>"
                continue
            }
            match = line.match(/^\s*[-*+]\s+(.*)$/)
            if (match) { if (!list) { out += "<ul>"; list = true } out += "<li>" + inline(match[1]) + "</li>"; continue }
            match = line.match(/^\s*\d+\.\s+(.*)$/)
            if (match) { if (!list) { out += "<ol>"; list = true } out += "<li>" + inline(match[1]) + "</li>"; continue }
            if (/^\s*>/.test(line)) { if (list) { out += "</ul>"; list = false } out += "<font color='" + root.theme.muted + "'><i>" + inline(line.replace(/^\s*>\s?/, "")) + "</i></font><br>"; continue }
            if (/^\|.*\|$/.test(line)) { if (list) { out += "</ul>"; list = false } out += "<font color='" + root.theme.primary + "'>" + inline(line) + "</font><br>"; continue }
            if (list) { out += "</ul>"; list = false }
            out += inline(line) + "<br>"
        }
        if (inCode) out += "<pre style='font-family: monospace'>" + esc(code.join("\n")) + "</pre>"
        if (list) out += "</ul>"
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
