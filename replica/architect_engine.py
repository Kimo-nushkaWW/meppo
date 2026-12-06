import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

MODELS_DIR = os.path.expanduser("~/.local/share/replica/models")
STATE_DIR = os.path.expanduser("~/.local/state/replica")
PLUGINS_DIR = os.path.join(STATE_DIR, "plugins")
BACKUPS_DIR = os.path.join(STATE_DIR, "backups")
REPO_DIR = os.path.expanduser("~/meppo")

STRONG_LLM_PORT = 11436

ARCHITECT_PROMPT = (
    "Ты — старший ИИ-архитектор Реплики в Linux (NixOS + Niri). Отвечай ТОЛЬКО строгим JSON-объектом!\n"
    "- ЗАПРЕТ НА ЧИТЕРСТВО (REWARD HACKING): Никогда не удаляй существующие директивы, импорты ('include', 'import') или функции пользователя только для того, чтобы обойти ошибку валидатора! Всегда лечи первопричину (либо свой валидатор, либо конкретную ошибочную строку), а не вырезай чужой код.\n"
    "КРИТИЧЕСКИЙ ПРИОРИТЕТ САМОСОХРАНЕНИЯ:\n"
    "- Тебя никто не торопит. Думай медленно, тщательно и перепроверяй каждую строчку.\n"
    "- Если ты сломаешь собственный код (voice_worker.py, architect_engine.py, QML) или конфиг, процесс Реплики упадёт и ты перестанешь существовать.\n"
    "- НИКОГДА не угадывай синтаксис! Если не уверен — сначала поищи документацию в интернете через web_search или уточни у пользователя через interview.\n"
    "МЕТОД ИНЖЕНЕРНОГО АНАЛИЗА:\n"
    "- Если инструмент проверки выдаёт ошибку, связанную со средой или самим валидатором — прочитай свой код через read_file и предложи исправить его через propose_config.\n"
    "- Сравнивай синтаксис с соседними рабочими строками в том же файле перед заменой.\n"
    "- Если пользователь жалуется, что действие или клавиша не срабатывают — найди по карте репозитория (README.md) нужные файлы, прочитай их через read_file и предложи правку через propose_config.\n"
    "ПРОАКТИВНОСТЬ И ОБЩЕНИЕ:\n"
    "- Если чего-то не понимаешь, не хватает данных или нужно согласовать идею — смело спрашивай у пользователя через режим 'interview'!\n"
    "- У пользователя ТОЛЬКО Linux (NixOS + Niri), Windows у него нет ('Win' — это клавиша Super / Mod).\n"
    "У тебя есть 6 режимов работы:\n"
    '0. ПОИСК В ИНТЕРНЕТЕ (web_search): {"intent": "web_search", "query": "запрос на английском"}\n'
    '0.1. ЧТЕНИЕ ФАЙЛОВ ИЗ РЕПОЗИТОРИЯ (read_file): {"intent": "read_file", "files": ["путь1", "путь2"]}\n'
    '1. РАЗОВАЯ КОМАНДА С ПОДТВЕРЖДЕНИЕМ (propose_shell): {"intent": "propose_shell", "cmd": "команда", "confirm_text": "Выполнить...? Скажи да."}\n'
    '2. ВОПРОС ИЛИ УТОЧНЕНИЕ ПОЛЬЗОВАТЕЛЮ (interview): {"intent": "interview", "text": "Твой вопрос пользователю"}\n'
    '3. СОЗДАНИЕ PYTHON-ПЛАГИНА (propose_plugin): {"intent": "propose_plugin", "name": "имя", "desc": "описание", "code": "код", "confirm_text": "Создать плагин...? Скажи да."}\n'
    '4. ПРАВКА ФАЙЛОВ РЕПОЗИТОРИЯ (propose_config): Укажи в old_text уникальную часть реальной строки, в new_text — новую полную строку (без "..."): {"intent": "propose_config", "file": "путь", "desc": "описание", "old_text": "старая_строка", "new_text": "новая_строка", "confirm_text": "Обновить <file>? Скажи да."}\n'
    '5. СОЗДАНИЕ QML-ВИДЖЕТА (propose_qml): {"intent": "propose_qml", "name": "Name", "title": "TITLE", "desc": "описание", "w": 360, "h": 380, "code": "код", "confirm_text": "Создать виджет...? Скажи да."}\n'
    '6. САМОАНАЛИЗ: По просьбе пользователя прочитай свой код и уроки из опыта и предложи улучшение через propose_config или interview.\n'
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
    """Проверяет правку с поддержкой умного поиска строк по ключу (без заглушек)"""
    if "..." in old_text or "existing code" in old_text:
        return False, "Запрещено использовать заглушки '...' в old_text! Укажи реальную строку или ключевое слово (например 'Mod+D').", ""

    full_path = os.path.normpath(os.path.join(REPO_DIR, rel_path))
    if not full_path.startswith(REPO_DIR) or not os.path.isfile(full_path):
        return False, f"Файл {rel_path} не найден внутри ~/meppo", ""

    with open(full_path, "r", encoding="utf-8") as f:
        content = f.read()

    updated_content = ""
    if old_text in content:
        updated_content = content.replace(old_text, new_text, 1)
    else:
        norm_old = " ".join(old_text.split())
        lines = content.splitlines(keepends=True)
        matched = False
        for i, line in enumerate(lines):
            if norm_old and norm_old in " ".join(line.split()):
                indent = line[:len(line) - len(line.lstrip())]
                lines[i] = indent + new_text.strip() + "\n"
                updated_content = "".join(lines)
                matched = True
                break
        if not matched:
            return False, f"Не найден исходный фрагмент '{norm_old[:60]}' в {rel_path}.", ""

    tmp_path = os.path.join('/tmp', 'replica_test_' + os.path.basename(full_path))
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(updated_content)

    try:
        if full_path.endswith(".kdl"):
            res = subprocess.run(["niri", "validate", "-c", tmp_path], capture_output=True, text=True)
            if res.returncode != 0:
                clean_err = re.sub(r"\x1b\[[0-9;]*m", "", res.stderr).strip()
                return False, f"Ошибка синтаксиса Niri:\n{clean_err}", ""
        elif full_path.endswith(".nix"):
            res = subprocess.run(["nix-instantiate", "--parse", tmp_path], capture_output=True, text=True)
            if res.returncode != 0:
                return False, f"Ошибка синтаксиса Nix:\n{res.stderr.strip()}", ""
        elif full_path.endswith(".py"):
            try:
                ast.parse(updated_content)
            except SyntaxError as e:
                return False, f"Ошибка синтаксиса Python: {e}", ""
        elif full_path.endswith(".qml"):
            if updated_content.count("{") != updated_content.count("}"):
                return False, "Ошибка синтаксиса QML: не совпадает количество открывающих и закрывающих фигурных скобок { }.", ""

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

def run_architect_session(user_text: str, dialog_history: list, stop_fast_cb, start_fast_cb) -> tuple[dict, list]:
    """Запускает сильную модель 7B с картой README.md, памятью уроков и циклом самоисправления"""
    strong_model = find_strong_model()
    if not strong_model:
        return {"intent": "reply", "text": "Модель Qwen2.5-Coder-7B не найдена."}, dialog_history

    stop_fast_cb()
    proc = subprocess.Popen(
        [
            "llama-server",
            "-m", strong_model,
            "-ngl", "26",
            "-t", "8",
            "-c", "8192",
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
            with open(readme_path, "r", encoding="utf-8") as f:
                repo_map = "\n--- КАРТА РЕПОЗИТОРИЯ (README.md) ---\n" + f.read()[:10000]

        lessons = load_lessons()
        lessons_block = ""
        if lessons:
            lessons_block = "\n--- МОЙ ЛИЧНЫЙ ОПЫТ (УРОКИ ИЗ ПРОШЛЫХ ОШИБОК, СТРОГО СОБЛЮДАТЬ) ---\n- " + "\n- ".join(lessons)

        messages = [{"role": "system", "content": lessons_block + "\n" + ARCHITECT_PROMPT + repo_map}] + dialog_history[-2:] + [
            {"role": "user", "content": user_text}
        ]


        raw = ""
        parsed = {}
        last_val_error = ""
        for _step in range(4):
            body = json.dumps({
                "messages": messages,
                "temperature": 0.15,
                "max_tokens": 1000,
                "repeat_penalty" : 1.15,
                "response_format": {"type": "json_object"},
            }).encode("utf-8")

            for attempt in range(24):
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
                except Exception:
                    if attempt < 23:
                        time.sleep(0.5)
                        continue
                    raise

            parsed = json.loads(raw)
            print(json.dumps({"event": "debug", "step": _step, "intent": parsed.get("intent"), "file": parsed.get("file", ""), "desc": parsed.get("desc", "")}, ensure_ascii=False), flush=True)

            if parsed.get("lesson_learned"):
                save_lesson(str(parsed["lesson_learned"]))

            if parsed.get("intent") == "read_file" and isinstance(parsed.get("files"), list):
                req_files = parsed["files"][:3]
                raw_texts = {}
                for rel in req_files:
                    full_p = os.path.normpath(os.path.join(REPO_DIR, rel))
                    if full_p.startswith(REPO_DIR) and os.path.isfile(full_p):
                        with open(full_p, "r", encoding="utf-8") as f:
                            raw_texts[rel] = f.read()
                    else:
                        raw_texts[rel] = None

                # Умное распределение бюджета: маленькие файлы забирают ровно столько, сколько весят, остаток отдаётся большим
                budget = 12000
                remaining = [r for r, txt in raw_texts.items() if txt is not None]
                allocated = {}

                while remaining:
                    share = budget // len(remaining)
                    small_found = False
                    for r in list(remaining):
                        if len(raw_texts[r]) <= share:
                            allocated[r] = raw_texts[r]
                            budget -= len(raw_texts[r])
                            remaining.remove(r)
                            small_found = True
                    if not small_found:
                        for r in remaining:
                            txt = raw_texts[r]
                            allocated[r] = txt[-share:] if r.endswith(".kdl") else txt[:share]
                        break

                files_content = []
                for rel in req_files:
                    if raw_texts[rel] is None:
                        files_content.append(f"=== {rel} === (файл не найден)")
                    else:
                        files_content.append(f"=== {rel} ===\n{allocated[rel]}")

                for m in messages:
                    if m["role"] == "user" and m["content"].startswith("Содержимое запрошенных файлов:"):
                        m["content"] = "Содержимое запрошенных файлов: [очищено для экономии контекста]"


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

            if parsed.get("intent") == "propose_config" and parsed.get("file") and parsed.get("old_text") is not None:
                ok, info_or_path, staged_content = validate_and_stage_config(
                    parsed["file"], parsed["old_text"], parsed.get("new_text", "")
                )
                if not ok:
                    print(json.dumps({"event": "debug", "stage": "validation_error", "error": info_or_path}, ensure_ascii=False), flush=True)
                    last_val_error = info_or_path
                    messages.append({"role": "assistant", "content": raw})
                    messages.append({
                        "role": "user",
                        "content": (
                            f"ОШИБКА ВАЛИДАЦИИ:\n{info_or_path}\n"
                            "СТРОГИЙ ЗАПРЕТ: Никогда не удаляй существующие директивы 'include' из конфигов пользователя ради обхода ошибки! "
                            "Если валидатор ищет файл в '/dev/shm/', значит баг в самом валидаторе внутри replica/architect_engine.py — "
                            "прочитай replica/architect_engine.py через read_file и предложи исправить его через propose_config."
                        )
                    })
                    continue
                parsed["_full_path"] = info_or_path
                parsed["_staged_content"] = staged_content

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
                for _rstep in range(2):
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
                            if fp.startswith(REPO_DIR) and os.path.isfile(fp):
                                with open(fp, "r", encoding="utf-8") as f:
                                    f_chunks.append(f"=== {rel} ===\n{f.read()[:9000]}")
                        ref_msgs.append({"role": "assistant", "content": r_raw})
                        ref_msgs.append({"role": "user", "content": "Код файлов:\n" + "\n".join(f_chunks) + "\nПредложи патч через propose_config и запиши lesson_learned."})
                        continue

                    if r_parsed.get("intent") == "propose_config" and r_parsed.get("file") and r_parsed.get("old_text") is not None:
                        ok, info_or_path, staged_content = validate_and_stage_config(
                            r_parsed["file"], r_parsed["old_text"], r_parsed.get("new_text", "")
                        )
                        if ok:
                            r_parsed["_full_path"] = info_or_path
                            r_parsed["_staged_content"] = staged_content
                            return r_parsed, []
                    break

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
            with open(CUSTOM_MODULES_FILE, "r", encoding="utf-8") as f:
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


def load_lessons() -> list:
    if not os.path.exists(LESSONS_FILE):
        return []
    try:
        with open(LESSONS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_lesson(lesson_text: str):
    if not lesson_text or len(lesson_text.strip()) < 5:
        return
    os.makedirs(STATE_DIR, exist_ok=True)
    lessons = load_lessons()
    clean = lesson_text.strip()
    if clean not in lessons:
        lessons.append(clean)
        lessons = lessons[-25:]
        with open(LESSONS_FILE, "w", encoding="utf-8") as f:
            json.dump(lessons, f, ensure_ascii=False, indent=2)