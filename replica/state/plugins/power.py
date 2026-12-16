import subprocess

def handle(text: str):
    t = text.lower()
    if "выключи компьютер" in t or "выключить пк" in t or "выруби комп" in t:
        return {
            "intent": "propose_shell",
            "cmd": "systemctl poweroff",
            "confirm_text": "Выключить компьютер? Скажи да."
        }
    if "перезагрузи компьютер" in t or "перезагрузка пк" in t or "перезагрузи пк" in t:
        return {
            "intent": "propose_shell",
            "cmd": "systemctl reboot",
            "confirm_text": "Перезагрузить компьютер? Скажи да."
        }
    return None
