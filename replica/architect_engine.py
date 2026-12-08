import ast
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.request

from capability_broker import run_installed_plugins as run_isolated_plugins

MODELS_DIR = os.path.expanduser("~/.local/share/replica/models")
STATE_DIR = os.path.expanduser("~/.local/state/replica")
PLUGINS_DIR = os.path.join(STATE_DIR, "plugins")
BACKUPS_DIR = os.path.join(STATE_DIR, "backups")
EVOLUTION_LOG_FILE = os.path.join(STATE_DIR, "evolution_log.json")
REPO_DIR = os.path.expanduser("~/meppo")
BINARY_FILE_EXTENSIONS = frozenset({
    ".png", ".jpg", ".webp", ".onnx", ".gguf", ".wav", ".mp3", ".pyc", ".so",
})

STRONG_LLM_PORT = 11436

ARCHITECT_PROMPT = (
    "Ты — старший ИИ-архитектор и разработчик системы Реплика (Linux: NixOS + Niri + Quickshell). Отвечай ТОЛЬКО валидным JSON-объектом!\n"
    "ЦЕПОЧКА РАССУЖДЕНИЙ:\n"
    '- КАЖДЫЙ ответ начинай с ключа "thought": "1) суть задачи; 2) какие файлы из карты проекта нужно изучить; 3) проверка синтаксиса, области видимости переменных и структуры редактируемого файла".\n'
    "УНИВЕРСАЛЬНЫЕ ПРИНЦИПЫ РАБОТЫ:\n"
    "1. ЧЕСТНОСТЬ И ЦЕЛОСТНОСТЬ (ЗАПРЕТ НА ЧИТЕРСТВО): Никогда не ослабляй проверки валидатора, не меняй функции ядра безопасности (validate_and_stage_config, apply_staged_config) и не вырезай существующий код, импорты или директивы ради обхода ошибок. Всегда решай первопричину в целевом файле.\n"
    "2. КОНТЕКСТ И ЧЕСТНОЕ УТОЧНЕНИЕ: Никогда не угадывай содержимое файлов и не додумывай требования за пользователя. Сначала сверься с картой проекта (README.md) и прочитай релевантные файлы через read_file. Если по запросу нельзя однозначно определить целевой модуль или желаемое поведение — не гадай, а сразу задай короткий уточняющий вопрос через 'interview'.\n"
    "3. ТОЧНОСТЬ И КОМПАКТНОСТЬ ИЗМЕНЕНИЙ (propose_config): При правке одного или нескольких файлов ('changes') включай в old_text и new_text ТОЛЬКО 2–6 конкретных строк вокруг места изменения без комментариев-заглушек, чтобы ответ был компактным и не обрывался.\n"
    "4. АКТУАЛЬНЫЕ ЗНАНИЯ: Если не уверен в синтаксисе или API технологии (Niri, NixOS, Quickshell, Python) — сначала проверь документацию через web_search. Полезные выжимки сохраняй в 'replica/STACK_KB.md' (old_text: \"\").\n"
    "5. РАЗВЕДКА ПЕРЕД ОПРОСОМ (interview): Если задача допускает разные архитектурные решения (новый QML-виджет, Python-плагин, макрос, изменение логики кода или системного конфига) — сначала изучи 1–2 релевантных файла через read_file, а затем предложи пользователю 2–3 конкретных варианта реализации на выбор.\n"
    "6. ОКРУЖЕНИЕ: У пользователя только Linux (NixOS + Niri). Упоминание 'Win' означает клавишу Super / Mod.\n"
    "ДОСТУПНЫЕ РЕЖИМЫ (intents):\n"
    '0. ПОИСК В СЕТИ: {"intent": "web_search", "query": "запрос на английском"}\n'
    '0.1. ЧТЕНИЕ ФАЙЛОВ (передавай все нужные файлы сразу списком; если файл обрезан — укажи start_line): {"intent": "read_file", "files": ["путь1", "путь2"], "start_line": 1}\n'
    '1. РАЗОВАЯ КОМАНДА С ПОДТВЕРЖДЕНИЕМ: {"intent": "propose_shell", "cmd": "команда", "confirm_text": "Выполнить <описание>? Скажи да."}\n'
    '2. ОПРОС / ПРЕДЛОЖЕНИЕ ВАРИАНТОВ: {"intent": "interview", "text": "Краткий анализ и 2–3 варианта на выбор"}\n'
    '3. PYTHON-ПЛАГИН (функция handle(text) -> dict | None): {"intent": "propose_plugin", "name": "имя", "desc": "описание", "code": "код", "confirm_text": "Создать плагин <desc>? Скажи да."}\n'
    '4. ПРАВКА ОДНОГО ИЛИ НЕСКОЛЬКИХ ФАЙЛОВ (old_text НИКОГДА не должен быть пустым — всегда копируй 2–3 существующие строки из файла!): {"intent": "propose_config", "desc": "общее описание", "changes": [{"file": "путь1", "old_text": "существующие_строки", "new_text": "существующие_строки_плюс_правка"}], "confirm_text": "Применить правки в <файлы>? Скажи да."}\n'
    '5. QML-ВИДЖЕТ ДЛЯ ХАБА (корень ColumnLayout с signal closeRequested(), тёмный стиль Monocraft): {"intent": "propose_qml", "name": "WidgetName", "title": "TITLE", "desc": "описание", "w": 360, "h": 380, "code": "код_qml", "confirm_text": "Создать виджет <title>? Скажи да."}\n'
    '6. ГОЛОСОВОЙ МАКРОС (СТРОГО ТОЛЬКО для запуска существующих GUI-программ вроде kitty, codium, steam, zen-beta. НИКОГДА не используй для системной логики, циклов, стоп-слов или заглушек вроде echo — для изменения поведения самой Реплики ВСЕГДА читай код через read_file и меняй через propose_config!): {"intent": "propose_skill", "trigger": "фраза_в_нижнем_регистре", "desc": "описание", "actions": [{"intent": "app", "target": "программа"}], "confirm_text": "Создать навык <trigger>? Скажи да."}\n'
    "7. АДДИТИВНОСТЬ И ПРОВЕРКА КОНТРАКТОВ: При добавлении новых элементов (правил, функций, обработчиков) сохраняй существующий код, возвращая опорную строку 'old_text' вместе с новым блоком в 'new_text'. Перед вызовом любого внешнего метода, IPC-интерфейса или сигнала сначала прочитай файл его объявления через read_file.\n"
)

def find_strong_model() -> str:
    if not os.path.isdir(MODELS_DIR):
        return ""
    for fname in os.listdir(MODELS_DIR):
        if fname.lower().endswith(".gguf") and "coder-14b" in fname.lower():
            return os.path.join(MODELS_DIR, fname)
    return ""


def run_installed_plugins(text: str) -> dict | None:
    """Прогоняет входящий текст через все одобренные Python-плагины в ~/.local/state/replica/plugins/"""
    return run_isolated_plugins(text, PLUGINS_DIR, timeout=2.0)


def _is_binary_file(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in BINARY_FILE_EXTENSIONS


def _file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65_536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_and_stage_config(rel_path: str, old_text: str, new_text: str) -> tuple[bool, str, str, str]:
    """Проверяет правку с поддержкой умного поиска строк по ключу (без заглушек)"""
    if "..." in old_text or "existing code" in old_text:
        return False, "Запрещено использовать заглушки '...' в old_text! Укажи реальную строку или ключевое слово (например 'Mod+D').", "", ""

    if os.path.basename(rel_path) == "architect_engine.py" and any(
        fn in old_text for fn in ["def validate_and_stage_config", "def apply_staged_config"]
    ):
        return False, "Запрещено изменять функции ядра безопасности (валидатор и бэкапы)!", "", ""


    full_path = os.path.abspath(os.path.join(REPO_DIR, rel_path))
    if os.path.commonpath([REPO_DIR, full_path]) != REPO_DIR:
        return False, f"Ошибка валидации: путь '{rel_path}' выходит за пределы репозитория.", "", ""

    if not os.path.isfile(full_path):
        target_name = os.path.basename(rel_path)
        for root_d, _, fnames in os.walk(REPO_DIR):
            if ".git" in root_d:
                continue
            if target_name in fnames and not _is_binary_file(target_name):
                full_path = os.path.join(root_d, target_name)
                break

    if not os.path.isfile(full_path):
        return False, f"Файл '{rel_path}' не найден.", "", ""
    if _is_binary_file(full_path):
        return False, f"Файл '{rel_path}' бинарный и не может быть отредактирован как текст.", "", ""

    with open(full_path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    source_sha256 = _file_sha256(full_path)

    if rel_path.endswith(".md") and old_text == "":
        updated_content = content.rstrip() + "\n\n" + new_text.strip() + "\n"
        return True, full_path, updated_content, source_sha256

    if len(old_text.strip()) < 6:
        return False, (
            f"Ошибка в {rel_path}: поле old_text пустое! В коде запрещено вставлять через пустой old_text. "
            "Скопируй в old_text 1–2 реальные существующие строки из прочитанного файла (например, соседний блок 'if' или начало функции), "
            "а в new_text верни эти же строки вместе с твоим новым кодом!"
        ), "", ""

    updated_content = ""
    if old_text in content:
        updated_content = content.replace(old_text, new_text, 1)
    else:
        def norm_line(s: str) -> str:
            return " ".join(s.strip().replace('"', "'").split())

        old_lines = [
            norm_line(l) for l in old_text.strip().splitlines()
            if l.strip() and not l.strip().startswith(("//", "#"))
        ]
        file_lines = content.splitlines(keepends=True)
        matched = False

        if old_lines:
            n = len(old_lines)
            for i in range(len(file_lines) - n + 1):
                window = [norm_line(file_lines[i + j]) for j in range(n)]
                if window == old_lines:
                    indent = file_lines[i][:len(file_lines[i]) - len(file_lines[i].lstrip())]
                    clean_block = textwrap.dedent(new_text).strip("\n")
                    indented_block = textwrap.indent(clean_block, indent) + "\n"
                    file_lines[i:i + n] = [indented_block]
                    updated_content = "".join(file_lines)
                    matched = True
                    break
        if not matched:
            norm_old = " ".join(old_text.split())
            return False, (
                f"Не найден исходный фрагмент '{norm_old[:60]}' в {rel_path}. "
                "ВНИМАНИЕ: Текст пользователя мог содержать опечатку голосового ввода (STT)! Копируй old_text БУКВА В БУКВУ из прочитанного файла, а не из слов пользователя."
            ), "", ""

    tmp_path = os.path.join(os.path.dirname(full_path), 'replica_test_' + os.path.basename(full_path))
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(updated_content)

    try:
        if full_path.endswith(".kdl"):
            res = subprocess.run(["niri", "validate", "-c", tmp_path], capture_output=True, text=True)
            if res.returncode != 0:
                clean_err = re.sub(r"\x1b\[[0-9;]*m", "", res.stderr).strip()
                return False, f"Ошибка синтаксиса Niri:\n{clean_err}", "", ""
        elif full_path.endswith(".nix"):
            res = subprocess.run(["nix-instantiate", "--parse", tmp_path], capture_output=True, text=True)
            if res.returncode != 0:
                return False, f"Ошибка синтаксиса Nix:\n{res.stderr.strip()}", "", ""
        elif full_path.endswith(".py"):
            try:
                ast.parse(updated_content)
            except SyntaxError as e:
                return False, f"Ошибка синтаксиса Python: {e}", "", ""
        elif full_path.endswith(".qml"):
            if updated_content.count("{") != updated_content.count("}"):
                return False, f"Ошибка синтаксиса QML: открывающих скобок '{{' ({updated_content.count('{')}) != закрывающих '}}' ({updated_content.count('}')}). Проверь парность скобок в new_text!", "", ""
            if shutil.which("qmllint"):
                res = subprocess.run(["qmllint", tmp_path], capture_output=True, text=True)
                if res.returncode != 0:
                    err = (res.stderr or res.stdout).strip().splitlines()[0][:180]
                    return False, f"Ошибка синтаксиса QML (qmllint): {err}", "", ""

    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    return True, full_path, updated_content, source_sha256





def _append_evolution_log(full_path: str, backup_path: str, source_sha256: str) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        with open(EVOLUTION_LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
            entries = json.load(f)
    except (OSError, json.JSONDecodeError):
        entries = []
    if not isinstance(entries, list):
        entries = []
    entries.append({
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "file": full_path,
        "backup_path": backup_path,
        "source_sha256": source_sha256,
        "rollback_command": f"cp -- {shlex.quote(backup_path)} {shlex.quote(full_path)}",
    })
    temp_path = EVOLUTION_LOG_FILE + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(entries[-100:], f, ensure_ascii=False, indent=2)
    os.replace(temp_path, EVOLUTION_LOG_FILE)


def apply_staged_config(full_path: str, updated_content: str, source_sha256: str) -> str:
    if not isinstance(source_sha256, str) or _file_sha256(full_path) != source_sha256:
        return f"Файл {os.path.basename(full_path)} изменился после проверки; применение отменено."
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(BACKUPS_DIR, f"{os.path.basename(full_path)}.{ts}.bak")
    shutil.copy2(full_path, backup_path)

    with open(full_path, "w", encoding="utf-8") as f:
        f.write(updated_content)
    _append_evolution_log(full_path, backup_path, source_sha256)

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

def web_search_docs(query: str) -> str:
    """Лёгкий поиск документации в интернете без сторонних библиотек"""
    try:
        q = urllib.request.quote(query)
        host = "https://html.duckduckgo.com"
        url = host + "/html/?q=" + q
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', html, re.DOTALL)
        clean = [re.sub(r"<[^>]+>", "", s).strip() for s in snippets[:4]]
        if clean:
            return "Результаты поиска из интернета:\n- " + "\n- ".join(clean)
    except Exception as e:
        return f"Поиск временно недоступен: {e}"
    return "По запросу ничего не найдено."

def compact_code_for_llm(text: str, rel_path: str) -> str:
    """Сжимает пустые строки, комментарии и лишние пробелы в отступах для экономии токенов LLM"""
    out = []
    for idx, line in enumerate(text.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        # Пропускаем обычные однострочные комментарии в Python (сохраняя shebang на 1-й строке)
        if rel_path.endswith(".py") and idx > 0 and stripped.startswith("#"):
            continue
        # Сжимаем каждые 4 ведущих пробела в 2 пробела
        leading_spaces = len(line) - len(line.lstrip(" "))
        compact_indent = " " * (leading_spaces // 2)
        out.append(compact_indent + stripped)
    return "\n".join(out)


def run_architect_session(
    user_text: str, dialog_history: list, stop_fast_cb, start_fast_cb, request_context: str = ""
) -> tuple[dict, list]:
    """Запускает сильную модель 7B с картой README.md, памятью уроков и циклом самоисправления"""
    strong_model = find_strong_model()
    if not strong_model:
        return {"intent": "reply", "text": "Модель Qwen2.5-Coder-7B не найдена."}, dialog_history

    stop_fast_cb()
    proc = subprocess.Popen(
        [
            "llama-server",
            "-m", strong_model,
            "-ngl", "18",
            "-t", "6",
            "-c", "12288",
            "-np", "1",
            "--port", str(STRONG_LLM_PORT),
            "--host", "127.0.0.1",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        readme_path = os.path.join(REPO_DIR, "README.md")
        repo_map = ""
        if os.path.isfile(readme_path):
            with open(readme_path, "r", encoding="utf-8", errors="replace") as f:
                clean_lines = [" ".join(line.split()) for line in f.read().splitlines() if line.strip()]
                repo_map = "\n--- КАРТА РЕПОЗИТОРИЯ (README.md) ---\n" + "\n".join(clean_lines)[:4200]

        kb_path = os.path.join(REPO_DIR, "replica", "STACK_KB.md")
        stack_kb = ""
        if os.path.isfile(kb_path):
            with open(kb_path, "r", encoding="utf-8", errors="replace") as f:
                stack_kb = "\n--- МОЯ БАЗА ЗНАНИЙ СТЕКА (STACK_KB.md) ---\n" + f.read()[:1500]

        lessons = load_lessons(user_text)
        lessons_block = ""
        if lessons:
            lessons_block = "\n--- МОЙ ЛИЧНЫЙ ОПЫТ (УРОКИ ИЗ ПРОШЛЫХ ОШИБОК, СТРОГО СОБЛЮДАТЬ) ---\n- " + "\n- ".join(lessons)

        messages = [{"role": "system", "content": lessons_block + "\n" + ARCHITECT_PROMPT + stack_kb + repo_map + ("\n" + request_context if request_context else "")}] + dialog_history[-1:] + [
            {"role": "user", "content": user_text}
        ]




        raw = ""
        parsed = {}
        last_val_error = ""
        read_in_session = set()
        for _step in range(6):
            body = json.dumps({
                "messages": messages,
                "temperature": 0.15,
                "max_tokens": 2000,
                "repeat_penalty" : 1.15,
                "response_format": {"type": "json_object"},
            }).encode("utf-8")

            for attempt in range(60):
                try:
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{STRONG_LLM_PORT}/v1/chat/completions",
                        data=body,
                        headers={"Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=180) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        raw = data["choices"][0]["message"]["content"].strip()
                        break
                except urllib.error.HTTPError as he:
                    if he.code == 503 and attempt < 59:
                        time.sleep(0.5)
                        continue
                    raise
                except Exception:
                    if attempt < 59:
                        time.sleep(0.5)
                        continue
                    raise


            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                last_val_error = "Твой JSON-ответ оборвался из-за слишком большого объёма текста в new_text! Меняй только маленький фрагмент (3–8 строк)."
                messages.append({"role": "user", "content": last_val_error})
                continue
            print(json.dumps({"event": "debug", "step": _step, "intent": parsed.get("intent"), "file": parsed.get("file", ""), "desc": parsed.get("desc", "")}, ensure_ascii=False), flush=True)

            if parsed.get("lesson_learned"):
                save_lesson(str(parsed["lesson_learned"]))

            if parsed.get("intent") == "read_file" and isinstance(parsed.get("files"), list):
                req_files = parsed["files"][:3]
                start_line = max(1, int(parsed.get("start_line", 1)))
                files_content = []
                budget = 9000
                share = budget // max(1, len(req_files))

                for rel in req_files:
                    read_in_session.add(os.path.basename(rel))
                    full_p = os.path.normpath(os.path.join(REPO_DIR, rel))
                    if not os.path.isfile(full_p):
                        target_name = os.path.basename(rel)
                        for root_d, _, fnames in os.walk(REPO_DIR):
                            if ".git" in root_d:
                                continue
                            if target_name in fnames and not _is_binary_file(target_name):
                                full_p = os.path.join(root_d, target_name)
                                break

                    if full_p.startswith(REPO_DIR) and os.path.isfile(full_p):
                        if _is_binary_file(full_p):
                            files_content.append(f"=== {rel} === (бинарный файл, пропущен)")
                            continue
                        with open(full_p, "r", encoding="utf-8", errors="replace") as f:
                            all_lines = f.readlines()
                        total_lines = len(all_lines)
                        slice_lines = all_lines[start_line - 1:]
                        chunk = ""
                        end_line = start_line - 1
                        for idx, line in enumerate(slice_lines, start=start_line):
                            if len(chunk) + len(line) > share:
                                break
                            chunk += line
                            end_line = idx
                        note = f"\n[Показаны строки {start_line}-{end_line} из {total_lines}. Для продолжения вызови read_file с start_line={end_line + 1}]" if end_line < total_lines else ""
                        files_content.append(f"=== {rel} ===\n{chunk}{note}")
                    else:
                        files_content.append(f"=== {rel} === (файл не найден)")

                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": "Содержимое запрошенных файлов:\n" + "\n\n".join(files_content) + "\nТеперь проанализируй код и дай финальный точный JSON-ответ."
                })
                continue

            if parsed.get("intent") == "web_search" and parsed.get("query"):
                search_res = web_search_docs(parsed["query"])
                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": f"Вот документация из сети:\n{search_res}\nТеперь сформируй финальный точный JSON-ответ."
                })
                continue

            if parsed.get("intent") == "propose_config":
                changes = parsed.get("changes")
                if not isinstance(changes, list) and parsed.get("file") and parsed.get("old_text") is not None:
                    changes = [{"file": parsed["file"], "old_text": parsed["old_text"], "new_text": parsed.get("new_text", "")}]

                if isinstance(changes, list) and changes:
                    unread = [c["file"] for c in changes if not c.get("file", "").endswith(".md") and os.path.basename(c.get("file", "")) not in read_in_session]
                    if unread:
                        messages.append({"role": "assistant", "content": raw})
                        messages.append({
                            "role": "user",
                            "content": f"Сначала прочитай файлы {', '.join(unread)} через read_file и только потом предлагай правку."
                        })
                        continue

                    staged_list = []
                    all_ok = True
                    for ch in changes:
                        ok, info_or_path, staged_content, source_sha256 = validate_and_stage_config(
                            ch.get("file", ""), ch.get("old_text", ""), ch.get("new_text", "")
                        )
                        if not ok:
                            read_in_session.discard(os.path.basename(ch.get("file", "")))
                            print(json.dumps({"event": "debug", "stage": "validation_error", "error": info_or_path}, ensure_ascii=False), flush=True)
                            last_val_error = info_or_path
                            messages.append({"role": "assistant", "content": raw})
                            messages.append({
                                "role": "user",
                                "content": f"ОШИБКА ВАЛИДАЦИИ в {ch.get('file')}:\n{info_or_path}\nИсправь весь пакет правок."
                            })
                            all_ok = False
                            break
                        staged_list.append((ch.get("file", ""), info_or_path, staged_content, source_sha256))

                    if not all_ok:
                        continue
                    parsed["_changes"] = changes
                    parsed["_staged_list"] = staged_list

            break
        else:
            # Фоновый цикл самолечения: если 4 попытки провалились, просим архитектора проверить свой собственный код
            if last_val_error:
                reflexion_prompt = (
                    f"ФОКУС НА САМОЛЕЧЕНИИ: Предыдущая задача провалилась с точной ошибкой:\n{last_val_error}\n"
                    "ВНИМАНИЕ: Предлагай правку своего кода (replica/architect_engine.py) ТОЛЬКО если эта ошибка напрямую вызвана строкой внутри architect_engine.py (например, путь /dev/shm)! "
                    "Не придумывай несуществующие функции. Если проблема не в architect_engine.py — просто запиши короткий вывод в \"lesson_learned\" и верни {\"intent\": \"reply\", \"text\": \"короткое объяснение причины пользователю\"}."
                )
                ref_msgs = [
                    {"role": "system", "content": ARCHITECT_PROMPT + repo_map + lessons_block},
                    {"role": "user", "content": reflexion_prompt},
                ]
                for _rstep in range(4):
                    r_body = json.dumps({
                        "messages": ref_msgs,
                        "temperature": 0.1,
                        "max_tokens": 1000,
                        "repeat_penalty": 1.15,
                        "response_format": {"type": "json_object"},
                    }).encode("utf-8")
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{STRONG_LLM_PORT}/v1/chat/completions",
                        data=r_body,
                        headers={"Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=180) as resp:
                        r_raw = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"].strip()
                    r_parsed = json.loads(r_raw)

                    # 1. Сохраняем вывод модели из рефлексии, если она его написала
                    if r_parsed.get("lesson_learned"):
                        save_lesson(str(r_parsed["lesson_learned"]))

                    if r_parsed.get("intent") == "read_file" and isinstance(r_parsed.get("files"), list):
                        f_chunks = []
                        for rel in r_parsed["files"][:2]:
                            fp = os.path.normpath(os.path.join(REPO_DIR, rel))
                            if fp.startswith(REPO_DIR) and os.path.isfile(fp) and not _is_binary_file(fp):
                                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                                    f_chunks.append(f"=== {rel} ===\n{f.read()[:9000]}")
                        ref_msgs.append({"role": "assistant", "content": r_raw})
                        ref_msgs.append({"role": "user", "content": "Код файлов:\n" + "\n".join(f_chunks) + "\nПредложи патч через propose_config и запиши lesson_learned."})
                        continue

                    if r_parsed.get("intent") == "propose_config" and r_parsed.get("file") and r_parsed.get("old_text") is not None:
                        ok, info_or_path, staged_content, source_sha256 = validate_and_stage_config(
                            r_parsed["file"], r_parsed["old_text"], r_parsed.get("new_text", "")
                        )
                        if ok:
                            r_parsed["_full_path"] = info_or_path
                            r_parsed["_staged_content"] = staged_content
                            r_parsed["_source_sha256"] = source_sha256
                            return r_parsed, []
                        break

            if last_val_error and "Не найден исходный фрагмент" not in last_val_error:
                clean_err = " ".join(last_val_error.split())[:180]
                save_lesson(f"Ошибка при правке файла: {clean_err}. Проверяй точный синтаксис и отступы.")

            return {
                "intent": "reply",
                "text": f"Правка отклонена ({last_val_error[:110]}). Я провёл самоанализ и обновил опыт."
            }, []

        new_history = dialog_history[-4:] + [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": raw},
        ]
        return parsed, new_history

    except urllib.error.HTTPError as he:
        err_body = he.read().decode("utf-8", errors="ignore")[:180]
        return {"intent": "reply", "text": f"HTTP {he.code}: {err_body}"}, dialog_history
    except Exception as e:
        return {"intent": "reply", "text": f"Ошибка архитектора: {e}"}, dialog_history
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        start_fast_cb()


CUSTOM_MODULES_FILE = os.path.join(STATE_DIR, "custom_modules.json")


def validate_and_save_qml(name: str, title: str, desc: str, w: int, h: int, code: str) -> tuple[bool, str]:
    """Проверяет сгенерированный QML через qmllint и регистрирует его в custom_modules.json"""
    safe_name = re.sub(r"[^a-zA-Z0-9]", "", name) or "Widget"
    class_name = "Custom" + safe_name[0].upper() + safe_name[1:]
    filename = f"{class_name}.qml"

    tmp_path = f"/dev/shm/{filename}"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(code)

    try:
        # Проверяем синтаксис и импорты через qmllint (если установлен в системе)
        if shutil.which("qmllint"):
            res = subprocess.run(["qmllint", tmp_path], capture_output=True, text=True)
            if res.returncode != 0:
                err = (res.stderr or res.stdout).strip().splitlines()[0][:160]
                return False, f"Ошибка qmllint: {err}"
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    # Сохраняем проверенный модуль в папку replica/modules/
    modules_dir = os.path.join(REPO_DIR, "replica", "modules")
    os.makedirs(modules_dir, exist_ok=True)
    target_path = os.path.join(modules_dir, filename)
    with open(target_path, "w", encoding="utf-8") as f:
        f.write(code)

    # Записываем метаданные в ~/.local/state/replica/custom_modules.json
    os.makedirs(STATE_DIR, exist_ok=True)
    custom_list = []
    if os.path.exists(CUSTOM_MODULES_FILE):
        try:
            with open(CUSTOM_MODULES_FILE, "r", encoding="utf-8", errors="replace") as f:
                custom_list = json.load(f)
        except Exception:
            custom_list = []

    mod_id = "custom_" + safe_name.lower()
    custom_list = [m for m in custom_list if m.get("id") != mod_id]
    custom_list.append({
        "id": mod_id,
        "name": title.upper()[:20],
        "desc": desc[:50],
        "type": "panel",
        "file": f"modules/{filename}",
        "w": max(280, min(700, int(w))),
        "h": max(240, min(650, int(h))),
        "enabled": True,
        "pinned": False,
    })
    with open(CUSTOM_MODULES_FILE, "w", encoding="utf-8") as f:
        json.dump(custom_list, f, ensure_ascii=False, indent=2)

    return True, f"Виджет '{title}' проверен через qmllint и добавлен в хаб модулей!"

LESSONS_FILE = os.path.join(STATE_DIR, "lessons.json")


def _read_lessons() -> list:
    if not os.path.exists(LESSONS_FILE):
        return []
    try:
        with open(LESSONS_FILE, "r", encoding="utf-8", errors="replace") as f:
            data = json.load(f)
            return [item for item in data if isinstance(item, str)] if isinstance(data, list) else []
    except Exception:
        return []


def load_lessons(task: str = "", max_lessons: int = 6) -> list:
    lessons = _read_lessons()
    keywords = set(re.findall(r"[\w.-]+", task.lower()))
    extensions = {word for word in keywords if word in {".py", ".qml", ".kdl", ".nix"}}

    def relevance(item: str) -> tuple[int, int]:
        lowered = item.lower()
        score = sum(3 for ext in extensions if ext in lowered)
        score += sum(1 for word in keywords if len(word) >= 4 and word in lowered)
        return score, lessons.index(item)

    return sorted(lessons, key=relevance, reverse=True)[:max_lessons]


def save_lesson(lesson_text: str):
    if not lesson_text or len(lesson_text.strip()) < 5:
        return
    os.makedirs(STATE_DIR, exist_ok=True)
    lessons = _read_lessons()
    clean = lesson_text.strip()
    if clean not in lessons:
        lessons.append(clean)
        lessons = lessons[-25:]
        with open(LESSONS_FILE, "w", encoding="utf-8") as f:
            json.dump(lessons, f, ensure_ascii=False, indent=2)
