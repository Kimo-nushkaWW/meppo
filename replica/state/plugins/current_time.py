from datetime import datetime
import re

_TIME_PATTERN = re.compile(
    r"^(?:(?:скажи|подскажи|покажи)\s+)?(?:сколько\s+(?:сейчас\s+)?времени|который\s+(?:сейчас\s+)?час|(?:какое|текущее)\s+(?:сейчас\s+)?время|время(?:\s+сейчас)?|сколько\s+время)$"
)


def handle(text: str) -> dict | None:
    normalized = re.sub(r"[^\w\s]", " ", text.lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if _TIME_PATTERN.match(normalized):
        now = datetime.now()
        return {"intent": "reply", "text": f"Сейчас {now.strftime('%H:%M')}."}
    return None
