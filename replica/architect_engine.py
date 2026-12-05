import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import time
import urllib.request

MODELS_DIR = os.path.expanduser("~/.local/share/replica/models")
STATE_DIR = os.path.expanduser("~/.local/state/replica")
PLUGINS_DIR = os.path.join(STATE_DIR, "plugins")
BACKUPS_DIR = os.path.join(STATE_DIR, "backups")
REPO_DIR = os.path.expanduser("~/meppo")

STRONG_LLM_PORT = 11436

ARCHITECT_PROMPT = (
    "Ты — старший ИИ-архитектор Реплики в NixOS + Niri. Отвечай ТОЛЬКО строгим JSON-объектом!\n"
    "ВАЖНО: Ты сам отлично знаешь команды Linux! Никогда не спрашивай у пользователя команду, если можешь составить её сам.\n"
    "У тебя есть 4 режима работы:\n"
    "1. РАЗОВАЯ КОМАНДА С ПОДТВЕРЖДЕНИЕМ (propose_shell): Если пользователь просит выполнить действие или узнать информацию из системы "
    "(внешний IP, температура, Bluetooth, свободное место и т.д.) — САМ составь команду Linux и попроси подтверждение.\n"
    "   Если команда возвращает текст (например IP или температуру), оберни её вывод в notify-send 'REPLICA' \"$(...)\", чтобы пользователь увидел ответ на экране!\n"
    '   {"intent": "propose_shell", "cmd": "notify-send \\"REPLICA\\" \\"$(curl -s ifconfig.me)\\"", "confirm_text": "Узнать внешний IP через curl ifconfig.me? Скажи да."}\n'
    "2. ОПРОС (interview): Задавай уточняющие вопросы ТОЛЬКО когда пользователь просит создать новый плагин или изменить конфиг Niri/NixOS, "
    "и при этом не указал свои личные предпочтения (какую клавишу назначить, какое слово-триггер выбрать):\n"
    '   {"intent": "interview", "text": "Твой уточняющий вопрос пользователю"}\n'
    "3. СОЗДАНИЕ PYTHON-ПЛАГИНА (propose_plugin): Когда все детали ясны, напиши компактный Python-файл.\n"
    "   В файле ОБЯЗАТЕЛЬНО должна быть функция handle(text: str) -> dict | None.\n"
    "   Если команда подходит под плагин, handle возвращает dict с ключами: "
    '   {"intent": "shell", "cmd": "команда_bash", "text": "описание"} или {"intent": "reply", "text": "ответ"}, иначе None.\n'
    "   Формат ответа:\n"
    '   {"intent": "propose_plugin", "name": "имя_файла_без_py", "desc": "что делает", '
    '"code": "полный код python с экранированными переносами \\n", '
    '"confirm_text": "Создать плагин <desc>? Скажи да."}\n'
    "4. ПРАВКА КОНФИГА NIRI ИЛИ NIXOS (propose_config): Если пользователь просит изменить файл в /home/kimo/meppo/ "
    "(например, niri/config.kdl или modules/home/niri.nix), верни ТОЧНЫЙ фрагмент для замены:\n"
    '   {"intent": "propose_config", "file": "относительный_путь_в_meppo", "desc": "что меняем", '
    '"old_text": "точная строка из файла", "new_text": "новая строка", '
    '"confirm_text": "Изменить <file>: <desc>? Скажи да."}\n'
    "Пути репозитория: /home/kimo/meppo/niri/config.kdl, /home/kimo/meppo/modules/home/niri.nix, /home/kimo/meppo/modules/home/soc-media.nix."
)

def find_strong_model() -> str:
    if not os.path.isdir(MODELS_DIR):
        return ""
    for fname in os.listdir(MODELS_DIR):
        if fname.lower().endswith(".gguf") and "coder-7b" in fname.lower():
            return os.path.join(MODELS_DIR, fname)
    return ""


def run_installed_plugins(text: str) -> dict | None:
    """Прогоняет входящий текст через все одобренные Python-плагины в ~/.local/state/replica/plugins/"""
    if not os.path.isdir(PLUGINS_DIR):
        return None

    for fname in sorted(os.listdir(PLUGINS_DIR)):
        if not fname.endswith(".py") or fname.startswith("_"):
            continue
        path = os.path.join(PLUGINS_DIR, fname)
        try:
            spec = importlib.util.spec_from_file_location(fname[:-3], path)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if hasattr(mod, "handle"):
                    res = mod.handle(text)
                    if isinstance(res, dict) and res.get("intent"):
                        return res
        except Exception:
            continue
    return None

def validate_and_stage_config(rel_path: str, old_text: str, new_text: str) -> tuple[bool, str, str]:
    """Проверяет правку во временном файле через niri validate или nix-instantiate --parse"""
    full_path = os.path.normpath(os.path.join(REPO_DIR, rel_path))
    if not full_path.startswith(REPO_DIR) or not os.path.isfile(full_path):
        return False, f"Файл {rel_path} не найден внутри ~/meppo", ""

    with open(full_path, "r", encoding="utf-8") as f:
        content = f.read()

    if old_text not in content:
        return False, f"Не найден исходный фрагмент в {rel_path} для точной замены.", ""

    updated_content = content.replace(old_text, new_text, 1)
    tmp_path = f"/dev/shm/replica_test_{os.path.basename(full_path)}"

    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(updated_content)

    try:
        if full_path.endswith(".kdl"):
            res = subprocess.run(["niri", "validate", "-c", tmp_path], capture_output=True, text=True)
            if res.returncode != 0:
                return False, f"Ошибка синтаксиса Niri: {res.stderr.strip()[:160]}", ""
        elif full_path.endswith(".nix"):
            res = subprocess.run(["nix-instantiate", "--parse", tmp_path], capture_output=True, text=True)
            if res.returncode != 0:
                return False, f"Ошибка синтаксиса Nix: {res.stderr.strip()[:160]}", ""
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    return True, full_path, updated_content


def apply_staged_config(full_path: str, updated_content: str) -> str:
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(BACKUPS_DIR, f"{os.path.basename(full_path)}.{ts}.bak")
    shutil.copy2(full_path, backup_path)

    with open(full_path, "w", encoding="utf-8") as f:
        f.write(updated_content)

    return f"Файл {os.path.basename(full_path)} обновлён! Бэкап сохранён в {backup_path}"


def save_validated_plugin(name: str, code: str) -> tuple[bool, str]:
    """Проверяет Python-код через ast.parse перед сохранением"""
    safe_name = re.sub(r"[^a-zA-Z0-9_]", "", name.lower()) or "custom_plugin"
    try:
        ast.parse(code)
    except SyntaxError as e:
        return False, f"Синтаксическая ошибка в сгенерированном коде: {e}"

    os.makedirs(PLUGINS_DIR, exist_ok=True)
    target_path = os.path.join(PLUGINS_DIR, f"{safe_name}.py")
    with open(target_path, "w", encoding="utf-8") as f:
        f.write(code)
    return True, f"Плагин '{safe_name}.py' проверен и подключён!"


def run_architect_session(user_text: str, dialog_history: list, stop_fast_cb, start_fast_cb) -> tuple[dict, list]:
    """Запускает сильную модель 7B для опроса, написания плагина, правки конфига или новой команды"""
    strong_model = find_strong_model()
    if not strong_model:
        return {"intent": "reply", "text": "Модель Qwen2.5-Coder-7B не найдена."}, dialog_history

    stop_fast_cb()
    proc = subprocess.Popen(
        [
            "llama-server",
            "-m", strong_model,
            "-ngl", "99",
            "-c", "3072",
            "--port", str(STRONG_LLM_PORT),
            "--host", "127.0.0.1",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        # Подсказываем модели содержимое основных конфигов для точных замен
        context_hint = ""
        for rel in ["niri/config.kdl", "modules/home/niri.nix"]:
            p = os.path.join(REPO_DIR, rel)
            if os.path.isfile(p):
                with open(p, "r", encoding="utf-8") as f:
                    context_hint += f"\n--- {rel} ---\n" + f.read()[:2500]

        messages = [{"role": "system", "content": ARCHITECT_PROMPT + context_hint}] + dialog_history[-6:] + [
            {"role": "user", "content": user_text}
        ]

        body = json.dumps({
            "messages": messages,
            "temperature": 0.15,
            "max_tokens": 700,
            "response_format": {"type": "json_object"},
        }).encode("utf-8")

        raw = ""
        for attempt in range(24):
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{STRONG_LLM_PORT}/v1/chat/completions",
                    data=body,
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    raw = data["choices"][0]["message"]["content"].strip()
                    break
            except Exception:
                if attempt < 23:
                    time.sleep(0.5)
                    continue
                raise

        parsed = json.loads(raw)
        new_history = dialog_history[-4:] + [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": raw},
        ]
        return parsed, new_history

    except Exception as e:
        return {"intent": "reply", "text": f"Ошибка архитектора: {e}"}, dialog_history
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        start_fast_cb()
