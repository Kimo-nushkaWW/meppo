import re


def handle(text: str) -> dict | None:
    phrase = re.sub(r"[^\w\s]", "", text.casefold()).strip()
    if phrase in {"переведи экран", "перевод экрана", "translate screen", "переведи надпись", "перевести экран"}:
        return {"intent": "ui", "target": "screen_translate", "text": "Выдели область для перевода."}
    if phrase in {"убери перевод", "очисти экран", "очисти оверлей", "закрой перевод"}:
        return {"intent": "ui", "target": "clear_overlays", "text": "Оверлей очищен."}
    return None
