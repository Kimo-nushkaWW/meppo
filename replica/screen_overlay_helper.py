import json, os, shutil, subprocess, sys, tempfile, urllib.request

os.environ["PATH"] = "/run/current-system/sw/bin:/etc/profiles/per-user/kimo/bin:" + os.environ.get("PATH", "")
STATE_FILE = os.path.expanduser("~/.local/state/replica/screen_overlays.json")

def load_items():
    try:
        data = json.load(open(STATE_FILE, encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []

def save_items(items):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)

def copy_clip(text):
    if text and shutil.which("wl-copy"):
        subprocess.run(["wl-copy"], input=text, text=True)

def ocr_image(img_path):
    if not shutil.which("tesseract"):
        return ""
    r = subprocess.run(["tesseract", img_path, "stdout", "-l", "eng+rus", "--psm", "3"], capture_output=True, text=True)
    lines = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    return "\n".join(lines)

def ask_local_llm(sys_msg, prompt):
    try:
        body = json.dumps({
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1,
            "max_tokens": 450
        }).encode("utf-8")
        req = urllib.request.Request("http://" + "127.0.0.1:11435/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return ""

def translate_text(text):
    if not text:
        return ""
    llm = ask_local_llm(
        "Ты точный переводчик и корректор OCR. Исправь мелкие опечатки распознавания и переведи иностранный (английский) текст на естественный русский язык. Сохраняй структуру строк и списков. Выводи ТОЛЬКО чистый итоговый текст на русском без вступлений.",
        text
    )
    if llm:
        return llm
    if shutil.which("trans"):
        try:
            r = subprocess.run(["trans", "-brief", ":ru", text], capture_output=True, text=True, timeout=8)
            out = r.stdout.strip()
            if out:
                return out
        except Exception:
            pass
    return text

def explain_text(text):
    if not text:
        return "Текст не распознан"
    llm = ask_local_llm(
        "Кратко и понятно объясни по-русски смысл этого текста, кода или ошибки (2-4 предложения без воды).",
        text
    )
    return llm if llm else translate_text(text)

def capture(mode="translate"):
    if not shutil.which("slurp") or not shutil.which("grim"):
        return
    sel = subprocess.run(["slurp", "-f", "%x %y %w %h"], capture_output=True, text=True)
    if sel.returncode != 0 or not sel.stdout.strip():
        return
    parts = sel.stdout.strip().split()
    if len(parts) != 4:
        return
    x, y, w, h = map(int, parts)
    if w < 8 or h < 8:
        return
    fd, tmp_png = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        subprocess.run(["grim", "-s", "2", "-g", f"{x},{y} {w}x{h}", tmp_png], check=True)
        raw_text = ocr_image(tmp_png)
        if not raw_text:
            result = "Текст не распознан"
        elif mode == "ocr":
            result = raw_text
            copy_clip(raw_text)
        elif mode == "explain":
            result = explain_text(raw_text)
        else:
            result = translate_text(raw_text)
        items = load_items()
        item_id = f"ov_{os.getpid()}_{len(items)}"
        items.append({
            "id": item_id,
            "x": x,
            "y": y,
            "w": w,
            "h": h,
            "source": raw_text,
            "text": result,
            "kind": mode
        })
        save_items(items)
    finally:
        if os.path.exists(tmp_png):
            os.remove(tmp_png)

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "translate"
    if cmd == "clear":
        save_items([])
    elif cmd == "remove" and len(sys.argv) > 2:
        target = sys.argv[2]
        save_items([i for i in load_items() if i.get("id") != target])
    elif cmd == "copy" and len(sys.argv) > 2:
        copy_clip(sys.argv[2])
    elif cmd in ("translate", "explain", "ocr"):
        capture(cmd)
    print(json.dumps(load_items(), ensure_ascii=False))
