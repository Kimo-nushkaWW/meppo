import os, re, subprocess

def handle(text: str):
    t = re.sub(r"[^\w\s]", "", text.lower()).strip()
    if t in {"переведи экран", "перевод экрана", "translate screen", "переведи надпись", "перевести экран"}:
        subprocess.Popen(["/etc/profiles/per-user/kimo/bin/replica-overlay", "translate"])
        return {"intent": "reply", "text": "Выдели область для перевода."}
    if t in {"убери перевод", "очисти экран", "очисти оверлей", "закрой перевод"}:
        subprocess.Popen(["/etc/profiles/per-user/kimo/bin/replica-overlay", "clear"])
        return {"intent": "reply", "text": "Оверлей очищен."}
    return None
