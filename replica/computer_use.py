import base64, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

STATE_DIR = os.environ.get("REPLICA_STATE_DIR", "") or os.path.expanduser("~/.local/state/replica")
OVERLAY_FILE = os.path.join(STATE_DIR, "screen_overlays.json")
ENV_FILE = os.path.expanduser("~/.config/replica/coder_api.env")

DANGEROUS_KEYWORDS = ("удалить", "delete", "remove", "оплатить", "pay", "купить", "buy", "отправить", "send", "пароль", "password", "форматировать")

def load_api_config():
    cfg = {"keys": [], "models": ["gemini-3-flash-preview", "gemini-3.5-flash-lite"]}
    if os.path.exists(ENV_FILE):
        for raw in open(ENV_FILE, encoding="utf-8"):
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip("\"\x27")
            if k == "REPLICA_GEMINI_API_KEYS" and v:
                cfg["keys"] = [x.strip() for x in v.split(",") if x.strip()]
            elif k == "REPLICA_GEMINI_MODELS" and v:
                cfg["models"] = [x.strip() for x in v.split(",") if x.strip()]
    env_k = os.environ.get("REPLICA_GEMINI_API_KEYS", "")
    if env_k:
        cfg["keys"] = [x.strip() for x in env_k.split(",") if x.strip()]
    return cfg

def focused_output():
    niri = shutil.which("niri") or "/run/current-system/sw/bin/niri"
    try:
        res = subprocess.run([niri, "msg", "-j", "focused-output"], capture_output=True, text=True, timeout=2)
        data = json.loads(res.stdout)
        logical = data.get("logical", data)
        return {
            "name": str(data.get("name", "DP-1")),
            "x": int(logical.get("x", 0)),
            "y": int(logical.get("y", 0)),
            "width": int(logical.get("width", 1920)),
            "height": int(logical.get("height", 1080)),
        }
    except Exception:
        return {"name": "DP-1", "x": 0, "y": 0, "width": 1920, "height": 1080}

def set_pointer_marker(gx, gy, label=""):
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        items = json.load(open(OVERLAY_FILE, encoding="utf-8"))
        if not isinstance(items, list):
            items = []
    except Exception:
        items = []
    items = [i for i in items if i.get("kind") != "point"]
    if gx is not None and gy is not None:
        items.append({
            "id": f"pt_{int(time.time() * 1000)}",
            "x": int(gx),
            "y": int(gy),
            "w": 44,
            "h": 44,
            "source": "",
            "text": label,
            "lines": [],
            "kind": "point"
        })
    with open(OVERLAY_FILE, "w", encoding="utf-8") as f:
        json.dump(items[-10:], f, ensure_ascii=False, indent=2)
        f.flush()

def capture_screen_b64(out_name):
    grim = shutil.which("grim") or "/etc/profiles/per-user/kimo/bin/grim"
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        subprocess.run([grim, "-o", out_name, path], check=True, timeout=4)
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode("ascii")
    finally:
        if os.path.exists(path):
            os.remove(path)

def call_gemini_vision(prompt, images_b64, max_tokens=2048):
    cfg = load_api_config()
    if not cfg["keys"]:
        return "", "Нет ключей REPLICA_GEMINI_API_KEYS в coder_api.env"
    parts = [{"text": prompt}]
    for img in images_b64:
        parts.append({"inline_data": {"mime_type": "image/png", "data": img}})
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": 0.15, "maxOutputTokens": max_tokens}
    }
    raw_body = json.dumps(payload).encode("utf-8")
    last_err = "Ошибка запроса"
    models = list(dict.fromkeys(cfg["models"] + ["gemini-2.5-flash", "gemini-2.0-flash"]))
    for model in models:
        for key in cfg["keys"]:
            url = chr(47).join(["https:", "", "generativelanguage." + "googleapis.com", "v1beta", "models", f"{model}:generateContent?key={key}"])
            req = urllib.request.Request(url, data=raw_body, headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    cands = data.get("candidates") or []
                    if cands:
                        res_parts = cands[0].get("content", {}).get("parts") or []
                        txt = "".join(p.get("text", "") for p in res_parts).strip()
                        if txt:
                            return txt, ""
            except urllib.error.HTTPError as e:
                last_err = f"HTTP {e.code}"
                if e.code in (404, 429, 403, 503):
                    continue
            except Exception as e:
                last_err = str(e)
    return "", last_err

def grid_to_global(nx, ny, out):
    gx = out["x"] + int((max(0, min(1000, nx)) / 1000.0) * out["width"])
    gy = out["y"] + int((max(0, min(1000, ny)) / 1000.0) * out["height"])
    return gx, gy

def perform_click(gx, gy, button="left", clicks=1):
    ydo = shutil.which("ydotool") or "/run/current-system/sw/bin/ydotool"
    if not ydo:
        return False
    subprocess.run([ydo, "mousemove", "--absolute", "-x", str(gx), "-y", str(gy)], check=False)
    time.sleep(0.08)
    btn_code = "0xC0" if button == "left" else ("0xC1" if button == "right" else "0xC2")
    for _ in range(clicks):
        subprocess.run([ydo, "click", btn_code], check=False)
        time.sleep(0.06)
    return True

def perform_type(text):
    wtype = shutil.which("wtype") or "/etc/profiles/per-user/kimo/bin/wtype"
    if wtype:
        subprocess.run([wtype, text], check=False)
        return True
    return False

def run_task(goal, live=False, max_steps=6):
    if socket.gethostname() != "sicily":
        return "Computer Use включён только на домашнем ПК sicily."
    out = focused_output()
    history = []
    try:
        for step in range(1, max_steps + 1):
            img_b64 = capture_screen_b64(out["name"])
            mode_desc = "LIVE (разрешены реальные клики и ввод)" if live else "GUIDE (только визуальная подсветка и объяснение без кликов)"
            prompt = (
                f"Ты GUI-агент на Linux Wayland (Niri). Режим: {mode_desc}.\n"
                f"Цель пользователя: {goal}\n"
                f"Выполненные шаги: {history}\n"
                "Проанализируй скриншот и выведи ТОЛЬКО ОДНУ следующую команду из грамматики Freefall:\n"
                "- point X Y \"подпись\" (координаты 0..1000)\n"
                "- click X Y (координаты 0..1000)\n"
                "- double X Y\n"
                "- type \"текст\"\n"
                "- press Return|Escape|Tab\n"
                "- scroll X Y -5 (или 5)\n"
                "- done \"краткий отчёт на русском\"\n"
                "Без markdown и без лишних строк."
            )
            reply, err = call_gemini_vision(prompt, [img_b64], max_tokens=1024)
            if err or not reply:
                return f"Не удалось проанализировать экран: {err}"
            cmd_line = reply.splitlines()[0].strip()
            history.append(cmd_line)
            if cmd_line.startswith("done"):
                msg = cmd_line[4:].strip().strip("\"\x27")
                return msg or "Задача выполнена."
            m_pt = re.match(r"^(point|click|double)\s+(\d+)\s+(\d+)(?:\s+[\"']?(.*?)[\"']?)?$", cmd_line)
            if m_pt:
                act, nx, ny, lbl = m_pt.group(1), int(m_pt.group(2)), int(m_pt.group(3)), (m_pt.group(4) or goal[:28])
                gx, gy = grid_to_global(nx, ny, out)
                set_pointer_marker(gx, gy, lbl)
                if not live or act == "point":
                    time.sleep(2.5)
                    return f"Показал на экране: {lbl}"
                if any(w in (goal + " " + lbl).lower() for w in DANGEROUS_KEYWORDS):
                    return f"Остановлено для безопасности перед действием: {lbl}"
                perform_click(gx, gy, "left", 2 if act == "double" else 1)
                time.sleep(0.45)
                continue
            m_tp = re.match(r"^type\s+[\"'](.*?)[\"']$", cmd_line)
            if m_tp and live:
                perform_type(m_tp.group(1))
                time.sleep(0.3)
                continue
            m_pr = re.match(r"^press\s+([A-Za-z0-9_+-]+)$", cmd_line)
            if m_pr and live:
                wtype = shutil.which("wtype") or "/etc/profiles/per-user/kimo/bin/wtype"
                if wtype:
                    subprocess.run([wtype, "-k", m_pr.group(1)], check=False)
                time.sleep(0.3)
                continue
            return f"Шаг: {cmd_line}"
        return "Достигнут лимит шагов."
    finally:
        set_pointer_marker(None, None)

def inspect_screen(question="Опиши интерфейс на экране и найди визуальные баги"):
    if socket.gethostname() != "sicily":
        return "Осмотр экрана VLM доступен только на ПК sicily."
    out = focused_output()
    b64 = capture_screen_b64(out["name"])
    prompt = chr(10).join([
        f"Ты UX/UI-инженер, который смотрит на экран Linux Wayland (Niri + Quickshell). Вопрос/жалоба пользователя: {question}",
        "Внимательно рассмотри скриншот и кратко опиши по-русски (3-5 предложений):",
        "1. Что реально видно на экране (особенно в виджетах Реплики/Quickshell).",
        "2. Есть ли серые/пустые прямоугольники, обрезанный текст, наложение элементов, проблемы с контрастом или скрытые кнопки.",
        "3. В чём вероятная визуальная причина проблемы."
    ])
    txt, err = call_gemini_vision(prompt, [b64], max_tokens=1536)
    return txt if txt else f"Не удалось осмотреть экран: {err}"

def qa_widget(widget_id):
    if socket.gethostname() != "sicily":
        return "Визуальный QA-тест виджетов доступен только на ПК sicily."
    qs = shutil.which("quickshell") or "/etc/profiles/per-user/kimo/bin/quickshell"
    out = focused_output()
    try:
        subprocess.run([qs, "ipc", "call", "replica", "toggle", widget_id], check=False, timeout=3)
        time.sleep(0.6)
        b64_before = capture_screen_b64(out["name"])
        plan_prompt = (
            f"Ты опытный UX/UI-тестировщик. На экране открыт виджет \x27{widget_id}\x27.\n"
            "Найди в нём безопасный интерактивный сценарий проверки (например, поле ввода или кнопку переключателя, НО НЕ кнопку закрытия крестик и НЕ сброс всей истории).\n"
            "Верни ТОЛЬКО JSON без markdown:\n"
            "{\"input_xy\": [x, y] или null, \"sample_text\": \"тестовый ввод\" или \"\", \"button_xy\": [x, y] или null, \"button_name\": \"название кнопки\"}"
        )
        plan_raw, err = call_gemini_vision(plan_prompt, [b64_before], max_tokens=1024)
        if err or not plan_raw:
            return f"Не удалось провести визуальный тест: {err}"
        plan = {}
        m_json = re.search(r"\{.*\}", plan_raw, flags=re.S)
        if m_json:
            try:
                plan = json.loads(m_json.group(0))
            except Exception:
                plan = {}
        actions_done = []
        inp = plan.get("input_xy")
        sample_txt = str(plan.get("sample_text") or "").strip()
        if isinstance(inp, list) and len(inp) == 2 and sample_txt:
            gx, gy = grid_to_global(int(inp[0]), int(inp[1]), out)
            set_pointer_marker(gx, gy, f"QA ввод: {sample_txt}")
            perform_click(gx, gy, "left", 1)
            time.sleep(0.2)
            perform_type(sample_txt)
            actions_done.append(f"ввёл \x27{sample_txt}\x27 в поле")
            time.sleep(0.35)
        btn = plan.get("button_xy")
        btn_name = str(plan.get("button_name") or "кнопка").strip()
        if isinstance(btn, list) and len(btn) == 2:
            gx, gy = grid_to_global(int(btn[0]), int(btn[1]), out)
            set_pointer_marker(gx, gy, f"QA клик: {btn_name}")
            perform_click(gx, gy, "left", 1)
            actions_done.append(f"нажал \x27{btn_name}\x27")
            time.sleep(0.6)
        b64_after = capture_screen_b64(out["name"])
        review_prompt = (
            f"Ты UX-тестировщик. Сравни виджет \x27{widget_id}\x27 на двух скриншотах (ДО и ПОСЛЕ действий: {actions_done}).\n"
            "Дай краткий, деловой отчёт на русском языке (3-5 предложений без служебных кодов):\n"
            "1. Качество вёрстки (отступы, контраст, обрезание текста, наложение элементов).\n"
            "2. Как отреагировал интерфейс на тестовое действие.\n"
            "3. Что можно улучшить для удобства пользователя."
        )
        verdict, err2 = call_gemini_vision(review_prompt, [b64_before, b64_after], max_tokens=2048)
        if verdict:
            return verdict
        return f"Тест завершён ({actions_done}), но итоговый отчёт не получен: {err2}"
    finally:
        set_pointer_marker(None, None)

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "guide"
    arg = " ".join(sys.argv[2:]) if len(sys.argv) > 2 else ""
    if mode == "qa":
        print(qa_widget(arg or "chat"))
    elif mode == "live":
        print(run_task(arg, live=True))
    else:
        print(run_task(arg, live=False))
