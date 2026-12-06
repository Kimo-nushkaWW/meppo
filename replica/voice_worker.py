#!/usr/bin/env python3
import atexit
import json
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import wave

import architect_engine

MODELS_DIR = os.path.expanduser("~/.local/share/replica/models")
STATE_DIR = os.path.expanduser("~/.local/state/replica")
SKILLS_FILE = os.path.join(STATE_DIR, "skills.json")

WHISPER_MODEL = os.path.join(MODELS_DIR, "ggml-small.bin")
WAV_PATH = "/dev/shm/replica_voice.wav"

FAST_LLM_PORT = 11435
STRONG_LLM_PORT = 11436

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 800
SILENCE_THRESHOLD = 300
MAX_SILENCE_CHUNKS = 22

BASE_WHISPER_PROMPT = "Реплика, NixOS, Niri, Wayland, Quickshell, JSON, config, skills, бинд, хоткей, Super, Mod."

def get_whisper_prompt() -> str:
    triggers = [s.get("trigger", "") for s in load_skills() if s.get("trigger")]
    if triggers:
        return BASE_WHISPER_PROMPT + " Команды: " + ", ".join(triggers) + "."
    return BASE_WHISPER_PROMPT

FAST_SYSTEM_PROMPT = (
    "Ты — быстрый маршрутизатор Реплика в NixOS + Niri. Отвечай ТОЛЬКО JSON-объектом.\n"
    "ГЛАВНОЕ ПРАВИЛО: Если пользователь просит выполнить ЛЮБУЮ команду, которой нет в списке ниже (узнать IP, проверить систему, включить Bluetooth, создать плагин, изменить конфиг NixOS/Niri) — "
    'НЕ ОТВЕЧАЙ САМ! Сразу верни: {"intent": "escalate"}\n'
    '- Если пользователь жалуется на работу Реплики, просит новую фичу или спрашивает то, чего нет в списке — сразу верни: {"intent": "escalate"}\n'
    "Твой ограниченный список базовых команд:\n"
    '- {"intent": "volume", "action": "up" | "down" | "mute" | "unmute" | "set", "value": 50}\n'
    '- {"intent": "media", "action": "play-pause" | "next" | "previous"}\n'
    '- {"intent": "app", "target": "zen-beta" | "kitty" | "Telegram" | "discord" | "steam" | "codium" | "thunar" | "steam steam://rungameid/570"}\n'
    '- {"intent": "open_file", "app": "codium", "query": "имя_файла"}\n'
    '- {"intent": "niri", "action": "close-window" | "fullscreen-window" | "focus-workspace" | "move-window-to-workspace", "target": "2"}\n'
    '- {"intent": "ui", "target": "notifications" | "launcher" | "clock" | "modules"}\n'
    '- {"intent": "record", "mode": "screen" | "mic"}\n'
    '- {"intent": "search", "query": "имя_файла_или_программы"}\n'
    '- {"intent": "reply", "text": "короткий ответ ТОЛЬКО на приветствие или простой разговор"}\n'
    "Твои пути: /home/kimo/.local/state/replica/skills.json, /home/kimo/.local/state/replica/modules.json, /home/kimo/meppo/replica/, /home/kimo/meppo/niri/config.kdl."
)

is_recording = False
record_thread = None
fast_llm_proc = None
llm_enabled = True

chat_history = []
def send_event(event_type: str, **kwargs):
    payload = {"event": event_type, **kwargs}
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def load_skills() -> list:
    if not os.path.exists(SKILLS_FILE):
        return []
    try:
        with open(SKILLS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_skill(skill_obj: dict):
    os.makedirs(STATE_DIR, exist_ok=True)
    skills = load_skills()
    trig = skill_obj["trigger"].lower().strip()
    skills = [s for s in skills if s.get("trigger", "").lower().strip() != trig]
    skills.append({
        "trigger": trig,
        "desc": skill_obj.get("desc", ""),
        "actions": skill_obj["actions"],
    })
    with open(SKILLS_FILE, "w", encoding="utf-8") as f:
        json.dump(skills, f, ensure_ascii=False, indent=2)


def find_model(keyword: str) -> str:
    if not os.path.isdir(MODELS_DIR):
        return ""
    for fname in os.listdir(MODELS_DIR):
        if fname.lower().endswith(".gguf") and keyword.lower() in fname.lower():
            return os.path.join(MODELS_DIR, fname)
    return ""


def start_fast_llm():
    global fast_llm_proc
    if fast_llm_proc and fast_llm_proc.poll() is None:
        return
    model_file = find_model("qwen2.5-3b")
    if not model_file:
        return

    fast_llm_proc = subprocess.Popen(
        [
            "llama-server",
            "-m", model_file,
            "-ngl", "99",
            "-c", "1024",
            "--port", str(FAST_LLM_PORT),
            "--host", "127.0.0.1",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def stop_fast_llm():
    global fast_llm_proc
    if fast_llm_proc and fast_llm_proc.poll() is None:
        fast_llm_proc.terminate()
        try:
            fast_llm_proc.wait(timeout=3)
        except Exception:
            fast_llm_proc.kill()
    fast_llm_proc = None


atexit.register(stop_fast_llm)


def calc_rms(pcm_bytes: bytes) -> float:
    count = len(pcm_bytes) // 2
    if count == 0:
        return 0.0
    shorts = struct.unpack(f"<{count}h", pcm_bytes)
    sum_squares = sum(s * s for s in shorts)
    return math.sqrt(sum_squares / count)


def check_custom_skills(text: str) -> dict | None:
    t = re.sub(r"[^\w\s]", "", text.lower()).strip()
    if not t or any(w in t for w in ["запомни", "научи", "создай", "новый навык"]):
        return None

    for skill in load_skills():
        trig = re.sub(r"[^\w\s]", "", skill.get("trigger", "").lower()).strip()
        if not trig:
            continue
        words = [w[:5] for w in trig.split() if len(w) > 2]
        if trig in t or (words and all(w in t for w in words)):
            return {
                "intent": "macro",
                "actions": skill.get("actions", []),
                "text": f"Выполняю: {skill.get('desc') or trig}",
            }
    return None


def parse_fast_intent(text: str) -> dict | None:
    plugin_res = architect_engine.run_installed_plugins(text)
    if plugin_res is not None:
        return plugin_res

    t = re.sub(r"[^\w\s]", "", text.lower()).strip()
    if not t:
        return {"intent": "none", "text": ""}

    custom = check_custom_skills(text)
    if custom is not None:
        return custom

    if t in ["громче", "погромче", "прибавь звук"]:
        return {"intent": "volume", "action": "up", "text": text}
    if t in ["сброс", "сбрось диалог", "забудь", "отмена"]:
        global in_interview, pending_item, chat_history
        in_interview = False
        pending_item = None
        chat_history = []
        return {"intent": "reply", "text": "Контекст диалога очищен."}
    if t in ["тише", "потише", "убавь звук"]:
        return {"intent": "volume", "action": "down", "text": text}
    if any(w in t for w in ["выключи звук", "отключи звук", "без звука", "мут", "mute"]):
        return {"intent": "volume", "action": "mute", "text": text}
    if any(w in t for w in ["включи звук", "верни звук", "размуть", "unmute"]):
        return {"intent": "volume", "action": "unmute", "text": text}
    if t in ["пауза", "паузу", "стоп", "продолжи", "плей", "play", "pause"]:
        return {"intent": "media", "action": "play-pause", "text": text}
    if t in ["следующий", "дальше", "скип", "next"]:
        return {"intent": "media", "action": "next", "text": text}

    return None

def search_local_system(query: str) -> str:
    results = []
    q = query.strip().lower()

    # 1. Проверяем, есть ли такая команда/программа в системе (which)
    which_res = subprocess.run(["which", q], capture_output=True, text=True)
    if which_res.returncode == 0:
        results.append(f"Бинарник в системе: {which_res.stdout.strip()}")

    # 2. Ищем файлы с похожим именем в репозитории ~/meppo и ~/.local/state/replica
    for base_dir in [os.path.expanduser("~/meppo"), STATE_DIR]:
        if not os.path.isdir(base_dir):
            continue
        for root_dir, _, files in os.walk(base_dir):
            if ".git" in root_dir:
                continue
            for fname in files:
                if q in fname.lower():
                    results.append(os.path.join(root_dir, fname))
                    if len(results) >= 5:
                        break

    if not results:
        return f"По запросу '{query}' ничего не найдено в ~/meppo и PATH."
    return "Найдено:\n" + "\n".join(results)

def query_llm_server(port: int, sys_prompt: str, messages_list: list, timeout_sec: int = 12) -> str:
    body = json.dumps({
        "messages": [{"role": "system", "content": sys_prompt}] + messages_list,
        "temperature": 0.1,
        "max_tokens": 250,
        "repeat_penalty" : 1.15,
        "response_format": {"type": "json_object"},
    }).encode("utf-8")

    for attempt in range(20):
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                data=body,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"].strip()
        except Exception:
            if attempt < 19:
                time.sleep(0.5)
                continue
            raise
    return ""

pending_item = None  # Хранит ожидающий подтверждения skill / plugin / config / shell
in_interview = False

def delegate_to_architect(text: str) -> dict:
    global pending_item, chat_history, in_interview
    send_event("state", state="thinking_hard")
    parsed, new_hist = architect_engine.run_architect_session(
        text, chat_history, stop_fast_llm, start_fast_llm
    )
    chat_history = new_hist
    intent = parsed.get("intent", "")

    if intent == "interview":
        in_interview = True
        return {"intent": "reply", "text": parsed.get("text", "Уточните детали.")}
    in_interview = False

    if intent == "propose_qml" and parsed.get("name") and parsed.get("code"):
        pending_item = parsed
        chat_history = []
        return {"intent": "reply", "text": parsed.get("confirm_text", f"Создать виджет '{parsed.get('title', parsed['name'])}'? Скажи 'да'.")}


    if intent == "propose_skill" and parsed.get("trigger") and parsed.get("actions"):
        pending_item = parsed
        chat_history = []
        return {"intent": "reply", "text": parsed.get("confirm_text", f"Создать навык '{parsed['trigger']}'? Скажи 'да'.")}

    if intent == "propose_plugin" and parsed.get("name") and parsed.get("code"):
        pending_item = parsed
        chat_history = []
        return {"intent": "reply", "text": parsed.get("confirm_text", f"Установить плагин '{parsed['name']}'? Скажи 'да'.")}

    if intent == "propose_config":
        if not parsed.get("_full_path"):
            return {"intent": "reply", "text": "Правка не прошла проверку безопасности."}
        pending_item = parsed
        chat_history = []
        return {"intent": "reply", "text": parsed.get("confirm_text", f"Применить правку в {parsed['file']}? Скажи 'да'.")}

    if intent == "propose_shell" and parsed.get("cmd"):
        # Жёсткий фильтр критически опасных системных команд
        banned = ["rm -rf /", "mkfs", "dd if=", ":(){", "> /dev/sd", "> /dev/nvme"]
        if any(b in parsed["cmd"] for b in banned):
            return {"intent": "reply", "text": "Команда заблокирована политикой безопасности."}
        pending_item = parsed
        chat_history = []
        return {"intent": "reply", "text": parsed.get("confirm_text", f"Выполнить команду: {parsed['cmd']}? Скажи 'да'.")}

    return parsed


def process_with_ai(text: str) -> dict:
    global pending_item, chat_history
    t_clean = re.sub(r"[^\w\s]", "", text.lower()).strip()

    # 1. Проверяем, не ждёт ли Реплика прямого подтверждения от тебя!
    if pending_item is not None:
        yes_words = ["да", "ага", "подтверждаю", "сохраняй", "запомни", "верно", "ок", "yes", "давай", "выполняй"]
        no_words = ["нет", "отмена", "не надо", "отбой", "no"]

        if any(w in t_clean.split() for w in yes_words):
            item = pending_item
            pending_item = None
            chat_history = []
            p_intent = item.get("intent")

            if p_intent == "propose_skill":
                save_skill(item)
                return {"intent": "reply", "text": f"Навык '{item['trigger']}' сохранён!"}
            if p_intent == "propose_plugin":
                ok, msg = architect_engine.save_validated_plugin(item["name"], item["code"])
                return {"intent": "reply", "text": msg}
            if p_intent == "propose_config":
                msg = architect_engine.apply_staged_config(item["_full_path"], item["_staged_content"])
                # Если Реплика обновил сам себя (architect_engine.py) — сразу перезагружаем модуль в памяти без перезапуска Quickshell!
                if item["_full_path"].endswith("architect_engine.py"):
                    import importlib
                    importlib.reload(architect_engine)
                    msg += " Модуль перезагружен на лету!"
                if item["_full_path"].endswith("voice_worker.py"):
                    stop_fast_llm()
                    send_event("result", intent="reply", text=msg + " Перезапускаю голосовой движок на лету...")
                    time.sleep(0.5)
                    os.execv(sys.executable, [sys.executable] + sys.argv)
                return {"intent": "reply", "text": msg}

            if p_intent == "propose_shell":
                return {"intent": "shell", "cmd": item["cmd"], "text": f"Выполняю: {item['cmd']}"}
            if p_intent == "propose_qml":
                ok, msg = architect_engine.validate_and_save_qml(
                    item["name"],
                    item.get("title", item["name"]),
                    item.get("desc", "Custom QML widget"),
                    item.get("w", 360),
                    item.get("h", 360),
                    item["code"],
                )
                return {"intent": "reply", "text": msg}

        elif any(w in t_clean.split() for w in no_words):
            pending_item = None
            chat_history = []
            return {"intent": "reply", "text": "Действие отменено."}
        else:
            # Пользователь ответил на уточняющий вопрос или поправил детали -> передаём обратно архитектору
            return delegate_to_architect(f"Уточнение к {json.dumps(pending_item, ensure_ascii=False)}: {text}")

    if in_interview:
        return delegate_to_architect(text)

    # 2. Если идёт опрос (в chat_history есть незавершённый диалог с архитектором) или запрос на разработку/правку конфига
    dev_keywords = [
        "запомни", "научи", "создай навык", "напиши плагин", "сделай плагин",
        "создай виджет", "сделай виджет", "напиши виджет",
        "поменяй конфиг", "измени конфиг", "добавь бинд",
        "допиши себя", "измени свой код", "обнови свой код", "доработай себя",
        "самоанализ", "подумай над улучшениями", "проанализируй себя"
    ]
    if any(w in t_clean for w in dev_keywords):
        return delegate_to_architect(text)

    if not llm_enabled:
        return {"intent": "reply", "text": f"Распознано: {text}"}

    # 3. Быстрая маршрутизация через 3B
    if not fast_llm_proc or fast_llm_proc.poll() is None:
        start_fast_llm()

    try:
        msgs = chat_history[-2:] + [{"role": "user", "content": text}]
        raw = query_llm_server(FAST_LLM_PORT, FAST_SYSTEM_PROMPT, msgs, timeout_sec=10)
        parsed = json.loads(raw)

        if parsed.get("intent") == "search" and parsed.get("query"):
            info = search_local_system(parsed["query"])
            return {"intent": "reply", "text": info}

        if parsed.get("intent") == "open_file" and parsed.get("query"):
            q = parsed["query"].strip().lower()
            app_bin = parsed.get("app", "codium")
            found_path = ""
            for base_dir in [os.path.expanduser("~/meppo"), STATE_DIR]:
                for root_dir, _, files in os.walk(base_dir):
                    if ".git" in root_dir:
                        continue
                    for fname in files:
                        if q in fname.lower():
                            found_path = os.path.join(root_dir, fname)
                            break
                    if found_path:
                        break
                if found_path:
                    break
            if found_path:
                return {"intent": "app", "target": f"{app_bin} {found_path}", "text": f"Открываю {found_path}"}
            return {"intent": "reply", "text": f"Не нашёл файл '{parsed['query']}'."}

        # Если 3B модель не знает команду -> передаём 7B архитектору, чтобы он предложил shell-команду с подтверждением!
        if parsed.get("intent") == "escalate" or "не умею" in parsed.get("text", "").lower():
            return delegate_to_architect(text)

        chat_history = [{"role": "user", "content": text}, {"role": "assistant", "content": raw}]
        return parsed
    except Exception:
        return delegate_to_architect(text)


def listen_and_transcribe():
    global is_recording
    send_event("state", state="listening")

    proc = subprocess.Popen(
        ["pw-cat", "--record", "--raw", "--rate", str(SAMPLE_RATE), "--channels", "1", "--format", "s16", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )

    frames = []
    speech_started = False
    silence_chunks = 0
    max_chunks = 20 * 12

    try:
        while is_recording and len(frames) < max_chunks:
            data = proc.stdout.read(CHUNK_SAMPLES * 2)
            if not data:
                break

            frames.append(data)
            rms = calc_rms(data)

            level = min(1.0, rms / 3500.0)
            send_event("level", value=round(level, 3))

            if rms > SILENCE_THRESHOLD:
                speech_started = True
                silence_chunks = 0
            elif speech_started:
                silence_chunks += 1
                if silence_chunks >= MAX_SILENCE_CHUNKS:
                    break
    finally:
        is_recording = False
        proc.terminate()
        proc.wait()

    if not frames or not speech_started:
        send_event("state", state="idle")
        return

    send_event("state", state="processing")

    raw_bytes = b"".join(frames)
    count = len(raw_bytes) // 2
    shorts = struct.unpack(f"<{count}h", raw_bytes)
    peak = max((abs(s) for s in shorts), default=1)
    gain = min(8.0, 22000.0 / max(1, peak))
    boosted = [max(-32768, min(32767, int(s * gain))) for s in shorts]

    with wave.open(WAV_PATH, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(struct.pack(f"<{count}h", *boosted))

    try:
        res = subprocess.run(
            [
                "whisper-cli",
                "-m", WHISPER_MODEL,
                "-f", WAV_PATH,
                "-l", "ru",
                "--prompt", get_whisper_prompt(),
                "-nt",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        recognized_text = " ".join(res.stdout.strip().split())
        send_event("debug", stage="whisper", text=recognized_text)


        fast = parse_fast_intent(recognized_text)
        if fast is not None:
            send_event("result", **fast)
        else:
            ai_result = process_with_ai(recognized_text)
            send_event("result", **ai_result)

    except Exception as e:
        send_event("error", message=str(e))
    finally:
        if os.path.exists(WAV_PATH):
            os.remove(WAV_PATH)
        send_event("state", state="idle")


def main():
    global is_recording, record_thread, llm_enabled
    start_fast_llm()
    send_event("ready")

    for line in sys.stdin:
        cmd = line.strip().lower()
        if cmd == "start" and not is_recording:
            is_recording = True
            record_thread = threading.Thread(target=listen_and_transcribe, daemon=True)
            record_thread.start()
        elif cmd == "stop" and is_recording:
            is_recording = False
        elif cmd == "llm_on":
            llm_enabled = True
            start_fast_llm()
        elif cmd == "llm_off":
            llm_enabled = False
            stop_fast_llm()


if __name__ == "__main__":
    main()