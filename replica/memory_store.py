import json, os, re, threading, time, urllib.request

try:
    from .atomic_json import atomic_update_json, atomic_write_json
except ImportError:
    from atomic_json import atomic_update_json, atomic_write_json

REPO_STATE_DIR = os.path.expanduser("~/meppo/replica/state")
LOCAL_STATE_DIR = os.environ.get("REPLICA_STATE_DIR") or os.path.expanduser("~/.local/state/replica")
MEMORY_FILE = os.path.join(REPO_STATE_DIR if os.path.isdir(REPO_STATE_DIR) else LOCAL_STATE_DIR, "memory.json")
THREAD_MEMORY_FILE = os.path.join(LOCAL_STATE_DIR, "thread_memory.json")
CHAT_THREADS_FILE = os.path.join(LOCAL_STATE_DIR, "chat_threads.json")
MAX_MEMORIES = 80


def _safe_write_json(path: str, value) -> None:
    """Keep the assistant usable when an external state directory is read-only."""
    try:
        atomic_write_json(path, value)
    except OSError:
        return


def _safe_update_json(path: str, update, default_factory):
    try:
        return atomic_update_json(path, update, default_factory)
    except OSError:
        return default_factory()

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
    _safe_write_json(MEMORY_FILE, items[-MAX_MEMORIES:])

def _classify_fact(text: str) -> str:
    t = text.lower()
    if any(w in t for w in ("путь", "/home/", "steam", "dota", "sicily", "ninkear", "nixos", "сервис", "конфиг")):
        return "environment"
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
    _safe_update_json(MEMORY_FILE, update, list)
    return True, f"Запомнила: {clean}"

def forget_fact(query: str) -> tuple[bool, str]:
    q = re.sub(r"\s+", " ", str(query or "")).lower().strip(" .,:;-")
    if len(q) < 2:
        return False, "Уточни, что именно нужно удалить из памяти."
    if q in ("всё", "все", "память", "всю память"):
        _safe_write_json(MEMORY_FILE, [])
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
    _safe_update_json(MEMORY_FILE, update, list)
    if not removed:
        return False, f"В памяти не нашлось записей про «{query}»."
    return True, f"Удалила из памяти ({len(removed)}): " + "; ".join(removed[:2])

def summarize_memories() -> str:
    items = load_memories()
    if not items:
        return "Долгосрочная память пока пуста. Расскажи о себе или скажи «Запомни, что...»."
    lines = [f"• [{it.get('category', 'fact')}] {it.get('text')}" for it in items[-12:]]
    return f"В памяти сохранено записей: {len(items)}. Последние:\n" + "\n".join(lines)

def format_memory_context(limit: int = 25) -> str:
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
    import random
    models = ["gemini-3-flash-preview", "gemini-3.1-flash-lite"]
    if os.path.exists(env_file):
        with open(env_file, encoding="utf-8") as stream:
            for raw in stream:
                line = raw.strip()
                if not line.startswith("REPLICA_GEMINI_MODELS="):
                    continue
                configured = line.split("=", 1)[1].strip().strip("\"'")
                model_names = [m.strip() for m in configured.split(",") if m.strip() and "helium" not in m]
                if model_names:
                    models = model_names + [m for m in models if m not in model_names]
    sample_keys = list(keys)
    random.shuffle(sample_keys)
    for model in models[:2]:
        for key in sample_keys[:5]:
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


def _live_thread_ids() -> set[str] | None:
    if not os.path.exists(CHAT_THREADS_FILE):
        return None
    try:
        with open(CHAT_THREADS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return None
        return {
            str(t.get("id"))
            for t in data
            if isinstance(t, dict) and t.get("id") and not t.get("deletedAt")
        }
    except Exception:
        return None


def _load_all_thread_memories() -> dict:
    if not os.path.exists(THREAD_MEMORY_FILE):
        return {}
    try:
        with open(THREAD_MEMORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        live = _live_thread_ids()
        if live is not None:
            pruned = {k: v for k, v in data.items() if k in live or k == "default"}
            if len(pruned) != len(data):
                _safe_write_json(THREAD_MEMORY_FILE, pruned)
            return pruned
        return data
    except Exception:
        return {}


def delete_thread_memory(thread_id: str) -> bool:
    tid = str(thread_id or "").strip()[:160]
    if not tid:
        return False
    removed = False
    def update(data):
        nonlocal removed
        if not isinstance(data, dict):
            return {}
        if tid in data:
            removed = True
            data = dict(data)
            del data[tid]
        return data
    _safe_update_json(THREAD_MEMORY_FILE, update, dict)
    return removed


def record_thread_note(thread_id: str, note: str) -> None:
    tid = str(thread_id or "default").strip()[:160]
    clean = re.sub(r"\s+", " ", str(note or "")).strip()[:400]
    if not tid or len(clean) < 4:
        return
    def update(data):
        if not isinstance(data, dict):
            data = {}
        entry = dict(data.get(tid) or {"notes": [], "history": []})
        notes = [str(n) for n in (entry.get("notes") or []) if str(n).strip() and str(n).strip() != clean]
        notes.append(clean)
        entry["notes"] = notes[-20:]
        entry["updated_at"] = time.time()
        data[tid] = entry
        if len(data) > 60:
            oldest = sorted(data.keys(), key=lambda k: float((data.get(k) or {}).get("updated_at") or 0))
            for k in oldest[:len(data) - 60]:
                del data[k]
        return data
    _safe_update_json(THREAD_MEMORY_FILE, update, dict)


def save_thread_dialog(thread_id: str, history: list) -> None:
    tid = str(thread_id or "default").strip()[:160]
    if not tid:
        return
    compact = []
    for msg in (history or [])[-24:]:
        if not isinstance(msg, dict) or msg.get("role") not in {"user", "assistant"}:
            continue
        content = msg.get("content")
        if isinstance(content, list):
            text = " ".join(str(p.get("text") or "") for p in content if isinstance(p, dict) and p.get("type") == "text")
        else:
            text = str(content or "")
        text = text.strip()
        if not text:
            continue
        if len(text) > 1200:
            text = text[:1000] + " ... " + text[-180:]
        compact.append({"role": msg["role"], "content": text})
    def update(data):
        if not isinstance(data, dict):
            data = {}
        entry = dict(data.get(tid) or {"notes": [], "history": []})
        entry["history"] = compact
        entry["updated_at"] = time.time()
        data[tid] = entry
        return data
    _safe_update_json(THREAD_MEMORY_FILE, update, dict)


def load_thread_dialog(thread_id: str) -> list[dict]:
    tid = str(thread_id or "default").strip()[:160]
    data = _load_all_thread_memories()
    entry = data.get(tid) if isinstance(data, dict) else None
    if not isinstance(entry, dict):
        return []
    hist = entry.get("history") or []
    return [m for m in hist if isinstance(m, dict) and m.get("role") in {"user", "assistant"} and m.get("content")]


def format_thread_memory(thread_id: str) -> str:
    tid = str(thread_id or "default").strip()[:160]
    data = _load_all_thread_memories()
    entry = data.get(tid) if isinstance(data, dict) else None
    if not isinstance(entry, dict):
        return ""
    notes = [str(n).strip() for n in (entry.get("notes") or []) if str(n).strip()]
    if not notes:
        return ""
    return chr(10) + "--- РАБОЧАЯ ПАМЯТЬ ТЕКУЩЕГО ЧАТА ---" + chr(10) + "- " + (chr(10) + "- ").join(notes[-15:])
