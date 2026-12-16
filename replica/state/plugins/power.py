import re, subprocess

def handle(text: str):
    t = re.sub(r"[^\w\s]", " ", text.lower())
    t = re.sub(r"\s+", " ", t).strip()
    if any(k in t for k in ("выключи комп", "выключи компьютер", "выключить пк", "выруби комп", "выключи ноут", "выключи ноутбук", "выключи систему")):
        return {
            "intent": "propose_shell",
            "cmd": "nohup sh -c \x27sleep 1 && systemctl poweroff\x27 >/dev/null 2>&1 &",
            "confirm_text": "Выключить устройство? Скажи да."
        }
    if any(k in t for k in ("перезагрузи", "перезагрузка", "ребут")):
        return {
            "intent": "propose_shell",
            "cmd": "nohup sh -c \x27sleep 1 && systemctl reboot\x27 >/dev/null 2>&1 &",
            "confirm_text": "Перезагрузить устройство? Скажи да."
        }
    if any(k in t for k in ("спящий режим", "в сон", "усыпи ноут", "усыпи комп")):
        return {
            "intent": "propose_shell",
            "cmd": "nohup sh -c \x27sleep 1 && systemctl suspend\x27 >/dev/null 2>&1 &",
            "confirm_text": "Перевести в спящий режим? Скажи да."
        }
    return None
