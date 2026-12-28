import json, os, re, threading, time, urllib.request

try:
    from .atomic_json import atomic_update_json, atomic_write_json
except ImportError:
    from atomic_json import atomic_update_json, atomic_write_json

REPO_STATE_DIR = os.path.expanduser("~/meppo/replica/state")
LOCAL_STATE_DIR = os.environ.get("REPLICA_STATE_DIR") or os.path.expanduser("~/.local/state/replica")
MEMORY_FILE = os.path.join(REPO_STATE_DIR if os.path.isdir(REPO_STATE_DIR) else LOCAL_STATE_DIR, "memory.json")
MAX_MEMORIES = 40

_PERSONAL_MARKERS = re.compile(
    r"\b(?:я\s+(?:люблю|предпочитаю|обычно|часто|редко|работаю|пишу|делаю|играю|использую|живу|учусь|не\s+люблю)|"
    r"мне\s+(?:нравится|не\s+нравится|удобнее|проще|важно|нужно)|"
    r"мой\s+(?:проект|пк|комп|ноут|ноутбук|любимый|основной)|"
    r"моя\s+(?:работа|цель|привычка|задача)|"
    r"у\s+меня\s+(?:есть|стоит|установлен))\b",
    re.IGNORECASE,
)

def load_memories() -> list[dict]:
    if not os.path.exists(MEMORY_FILE):
        return []
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        return [x for x in data if isinstance(x, dict) and str(x.get("text", "")).strip()]
    except Exception:
        return []

def _save_all(items: list[dict]) -> None:
    atomic_write_json(MEMORY_FILE, items[-MAX_MEMORIES:])

def _classify_fact(text: str) -> str:
    t = text.lower()
    if any(w in t for w in ("проект", "репозитор", "пишу", "разрабатываю", "делаю", "код", "бот", "сайт")):
        return "project"
    if any(w in t for w in ("люблю", "нравится", "предпочитаю", "не люблю", "бесит", "стиль", "тема", "шрифт")):
        return "preference"
    if any(w in t for w in ("обычно", "каждый день", "утром", "вечером", "привык", "всегда")):
        return "habit"
    return "fact"

def remember_fact(fact_text: str, category: str = "") -> tuple[bool, str]:
    clean = re.sub(r"\s+", " ", str(fact_text or "")).strip(" .,:;-")
    if len(clean) < 3:
        return False, "Уточни, что именно нужно запомнить."
    cat = category or _classify_fact(clean)
    def update(items):
        if not isinstance(items, list):
            items = []
        norm = clean.lower()
        items = [x for x in items if isinstance(x, dict) and str(x.get("text", "")).lower().strip() != norm]
        items.append({"text": clean, "category": cat, "updated_at": time.strftime("%Y-%m-%d %H:%M")})
        return items[-MAX_MEMORIES:]
    atomic_update_json(MEMORY_FILE, update, list)
    return True, f"Запомнила: {clean}"

def forget_fact(query: str) -> tuple[bool, str]:
    q = re.sub(r"\s+", " ", str(query or "")).lower().strip(" .,:;-")
    if len(q) < 2:
        return False, "Уточни, что именно нужно удалить из памяти."
    if q in ("всё", "все", "память", "всю память"):
        atomic_write_json(MEMORY_FILE, [])
        return True, "Долгосрочная память полностью очищена."
    stems = [w[:4] if len(w) > 3 else w for w in q.split() if len(w) > 1]
    removed: list[str] = []
    def update(items):
        nonlocal removed
        if not isinstance(items, list):
            items = []
        kept = []
        for it in items:
            if not isinstance(it, dict):
                continue
            txt = str(it.get("text", "")).lower()
            if q in txt or (stems and all(st in txt for st in stems)):
                removed.append(it.get("text", ""))
            else:
                kept.append(it)
        return kept[-MAX_MEMORIES:]
    atomic_update_json(MEMORY_FILE, update, list)
    if not removed:
        return False, f"В памяти не нашлось записей про «{query}»."
    return True, f"Удалила из памяти ({len(removed)}): " + "; ".join(removed[:2])

def summarize_memories() -> str:
    items = load_memories()
    if not items:
        return "Долгосрочная память пока пуста. Расскажи о себе или скажи «Запомни, что...»."
    lines = [f"• [{it.get('category', 'fact')}] {it.get('text')}" for it in items[-12:]]
    return f"В памяти сохранено записей: {len(items)}. Последние:\n" + "\n".join(lines)

def format_memory_context(limit: int = 12) -> str:
    items = load_memories()[-limit:]
    if not items:
        return ""
    joined = "; ".join(f"{it.get('text')} ({it.get('category', 'fact')})" for it in items)
    return f"[Долгосрочная память о пользователе: {joined}]"

def _extract_with_llm(user_text: str) -> str:
    env_file = os.path.expanduser("~/.config/replica/coder_api.env")
    keys = []
    if os.path.exists(env_file):
        for raw in open(env_file, encoding="utf-8"):
            if raw.strip().startswith("REPLICA_GEMINI_API_KEYS="):
                v = raw.split("=", 1)[1].strip().strip("\"'")
                keys = [k.strip() for k in v.split(",") if k.strip()]
    if not keys:
        return ""
    existing = "; ".join(it.get("text", "") for it in load_memories()[-15:])
    prompt = (
        "Ты модуль долгосрочной памяти ИИ-ассистента. Извлеки из реплики пользователя ТОЛЬКО один устойчивый факт "
        "о его личности, предпочтениях, привычках, железе или проектах (до 12 слов на русском, без кавычек). "
        "НЕ запоминай разовые команды, жалобы на баги или вопросы. Если устойчивого факта нет или он уже есть в списке — верни NONE.\n"
        f"Уже в памяти: {existing or 'пусто'}\n"
        f"Реплика: {user_text}"
    )
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 64},
    }).encode("utf-8")
    for model in ("gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"):
        for key in keys[:2]:
            url = chr(47).join(["https:", "", "generativelanguage." + "googleapis.com", "v1beta", "models", f"{model}:generateContent?key={key}"])
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    cands = data.get("candidates") or []
                    if cands:
                        parts = cands[0].get("content", {}).get("parts") or []
                        ans = "".join(p.get("text", "") for p in parts).strip().strip("\"'.")
                        if ans and ans.upper() != "NONE" and len(ans) >= 5:
                            return ans
            except Exception:
                continue
    return ""

def auto_observe_message(user_text: str) -> None:
    clean = re.sub(r"\s+", " ", str(user_text or "")).strip()
    if len(clean) < 10 or len(clean) > 350:
        return
    if clean.lower().startswith(("запомни", "забудь", "что ты", "покажи", "открой", "включи", "выключи", "перезагрузи")):
        return
    if not _PERSONAL_MARKERS.search(clean):
        return
    def _bg():
        fact = _extract_with_llm(clean)
        if fact:
            remember_fact(fact)
    threading.Thread(target=_bg, daemon=True).start()
