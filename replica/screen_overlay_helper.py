import json, os, shutil, subprocess, sys, tempfile, time, urllib.request

# The helper is launched by a background Wayland process.  Its executable
# search path is supplied by Home Manager, rather than inherited implicitly
# from a shell or from Niri.
_extra_paths = [
    os.environ.get("REPLICA_BIN_PATH", ""),
    os.path.expanduser("~/.local/state/nix/profiles/home-manager/home-path/bin"),
    os.path.expanduser("~/.nix-profile/bin"),
    "/etc/profiles/per-user/kimo/bin",
    "/run/current-system/sw/bin",
    os.environ.get("PATH", ""),
]
os.environ["PATH"] = ":".join([p for p in _extra_paths if p])
STATE_DIR = os.environ.get("REPLICA_STATE_DIR", "") or os.path.expanduser("~/.local/state/replica")
STATE_FILE = os.path.join(STATE_DIR, "screen_overlays.json")


def executable(name):
    return shutil.which(name)

def load_items():
    if not STATE_FILE:
        return []
    try:
        data = json.load(open(STATE_FILE, encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []

def save_items(items):
    if not STATE_FILE:
        return
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
        f.flush()

def copy_clip(text):
    command = executable("wl-copy")
    if text and command:
        subprocess.run([command], input=text, text=True)

def sample_bg_color(ppm_path, x, y, w, h):
    try:
        with open(ppm_path, "rb") as f:
            magic = f.readline().strip()
            if magic != b"P6":
                return "#181a20", "#f1f5f9"
            line = f.readline()
            while line.startswith(b"#"):
                line = f.readline()
            img_w, img_h = map(int, line.split())
            maxv = int(f.readline().strip())
            raw = f.read()
        pts = [
            (max(0, x - 2), max(0, y - 2)),
            (min(img_w - 1, x + w + 2), max(0, y - 2)),
            (max(0, x - 2), min(img_h - 1, y + h + 2)),
            (min(img_w - 1, x + w + 2), min(img_h - 1, y + h + 2)),
            (min(img_w - 1, x + w // 2), max(0, y - 1)),
        ]
        rs, gs, bs = [], [], []
        for px, py in pts:
            idx = (py * img_w + px) * 3
            if idx + 2 < len(raw):
                rs.append(raw[idx]); gs.append(raw[idx+1]); bs.append(raw[idx+2])
        if not rs:
            return "#181a20", "#f1f5f9"
        rs.sort(); gs.sort(); bs.sort()
        r, g, b = rs[len(rs)//2], gs[len(gs)//2], bs[len(bs)//2]
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        fg = "#111318" if lum > 140 else "#f8fafc"
        return f"#{r:02x}{g:02x}{b:02x}", fg
    except Exception:
        return "#181a20", "#f1f5f9"

def ocr_lines_with_boxes(png_path, ppm_path, scale=2):
    command = executable("tesseract")
    if not command:
        return []
    r = subprocess.run([command, png_path, "stdout", "-l", "eng+rus", "--psm", "3", "tsv"], capture_output=True, text=True)
    groups = {}
    order = []
    for row in r.stdout.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12:
            continue
        word = cols[11].strip()
        try:
            conf = float(cols[10])
        except Exception:
            conf = -1
        if not word or conf < 25:
            continue
        key = (cols[2], cols[3], cols[4])
        left, top, width, height = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9])
        if key not in groups:
            groups[key] = {"words": [], "x1": left, "y1": top, "x2": left + width, "y2": top + height}
            order.append(key)
        g = groups[key]
        g["words"].append(word)
        g["x1"] = min(g["x1"], left)
        g["y1"] = min(g["y1"], top)
        g["x2"] = max(g["x2"], left + width)
        g["y2"] = max(g["y2"], top + height)
    lines = []
    for k in order:
        g = groups[k]
        txt = " ".join(g["words"])
        lx = int(g["x1"] / scale)
        ly = int(g["y1"] / scale)
        lw = max(20, int((g["x2"] - g["x1"]) / scale))
        lh = max(14, int((g["y2"] - g["y1"]) / scale))
        bg, fg = sample_bg_color(ppm_path, g["x1"], g["y1"], g["x2"] - g["x1"], g["y2"] - g["y1"])
        lines.append({"text": txt, "x": lx, "y": ly, "w": lw, "h": lh, "bg": bg, "fg": fg})
    return lines

def ask_local_llm(sys_msg, prompt):
    try:
        body = json.dumps({
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1,
            "max_tokens": 550
        }).encode("utf-8")
        req = urllib.request.Request("http://" + "127.0.0.1:11435/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return ""

def translate_lines_batch(lines):
    if not lines:
        return []
    numbered = "\n".join(f'[{i}] {ln["text"]}' for i, ln in enumerate(lines))
    sys_msg = (
        "Ты inline-переводчик текста на изображении. Переведи каждую пронумерованную строку на естественный русский язык. "
        "Строго сохраняй формат [номер] перевод на каждой строке. Не объединяй и не пропускай строки. Никаких пояснений."
    )
    out = ask_local_llm(sys_msg, numbered)
    mapped = {}
    if out:
        for row in out.splitlines():
            row = row.strip()
            if row.startswith("[") and "]" in row:
                idx_s, val = row[1:].split("]", 1)
                if idx_s.isdigit():
                    mapped[int(idx_s)] = val.strip()
    res = []
    for i, ln in enumerate(lines):
        tr = mapped.get(i, "")
        trans = executable("trans")
        if not tr and trans:
            try:
                r = subprocess.run([trans, "-brief", ":ru", ln["text"]], capture_output=True, text=True, timeout=6)
                tr = r.stdout.strip()
            except Exception:
                tr = ""
        item = dict(ln)
        item["source"] = ln["text"]
        item["translated"] = tr if tr else ln["text"]
        res.append(item)
    return res

def explain_text(text):
    if not text:
        return "Текст не распознан"
    llm = ask_local_llm("Кратко и понятно объясни по-русски смысл этого текста, кода или ошибки (2-4 предложения).", text)
    return llm if llm else text


def read_primary_selection():
    command = executable("wl-paste")
    if not command:
        return ""
    try:
        result = subprocess.run(
            [command, "--primary", "--no-newline"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    except Exception:
        return ""


def focused_output():
    command = executable("niri")
    if not command:
        return {"name": "", "x": 0, "y": 0, "width": 1920, "height": 1080}
    try:
        result = subprocess.run(
            [command, "msg", "-j", "focused-output"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        data = json.loads(result.stdout)
        logical = data.get("logical", data)
        return {
            "name": str(data.get("name", "")),
            "x": int(logical.get("x", 0)),
            "y": int(logical.get("y", 0)),
            "width": int(logical.get("width", 1920)),
            "height": int(logical.get("height", 1080)),
        }
    except Exception:
        return {"name": "", "x": 0, "y": 0, "width": 1920, "height": 1080}


def selection_overlay(mode, text):
    output = focused_output()
    if mode == "translate":
        translated = ask_local_llm(
            "Переведи текст на естественный русский язык. Верни только перевод.", text
        )
        body = translated or text
    elif mode == "explain":
        body = explain_text(text)
    else:
        body = text
        copy_clip(text)
    return {
        "id": f"ov_{os.getpid()}_{int(time.time() * 1000)}",
        "x": output["x"] + 24,
        "y": output["y"] + 96,
        "w": min(720, max(280, output["width"] - 48)),
        "h": 96,
        "screen": output["name"],
        "source": text,
        "text": body,
        "lines": [],
        "kind": mode,
    }

def capture_selection(mode="translate"):
    selection = read_primary_selection()
    if not selection:
        return
    items = (load_items() + [selection_overlay(mode, selection)])[-10:]
    save_items(items)

def capture(mode="translate"):

    slurp = executable("slurp")
    grim = executable("grim")
    if not slurp or not grim:
        return
    sel = subprocess.run([slurp, "-f", "%x %y %w %h"], capture_output=True, text=True)
    if sel.returncode != 0 or not sel.stdout.strip():
        return
    parts = sel.stdout.strip().split()
    if len(parts) != 4:
        return
    x, y, w, h = map(int, parts)
    if w < 8 or h < 8:
        return
    fd1, tmp_png = tempfile.mkstemp(suffix=".png")
    fd2, tmp_ppm = tempfile.mkstemp(suffix=".ppm")
    os.close(fd1); os.close(fd2)
    try:
        subprocess.run([grim, "-s", "2", "-g", f"{x},{y} {w}x{h}", tmp_png], check=True)
        subprocess.run([grim, "-t", "ppm", "-s", "2", "-g", f"{x},{y} {w}x{h}", tmp_ppm], check=True)
        lines = ocr_lines_with_boxes(tmp_png, tmp_ppm, scale=2)
        raw_text = "\n".join(ln["text"] for ln in lines)
        if mode == "translate":
            tr_lines = translate_lines_batch(lines)
            full_tr = "\n".join(ln["translated"] for ln in tr_lines)
            if not tr_lines:
                tr_lines = [{"x": 8, "y": 8, "w": max(160, w - 16), "h": 24, "bg": "#181a20", "fg": "#f1f5f9", "source": "", "translated": "Текст не распознан"}]
                full_tr = "Текст не распознан"
        elif mode == "ocr":
            tr_lines = []
            full_tr = raw_text if raw_text else "Текст не распознан"
            copy_clip(raw_text)
        else:
            tr_lines = []
            full_tr = explain_text(raw_text)
        items = load_items()
        item_id = f"ov_{os.getpid()}_{len(items)}"
        items.append({
            "id": item_id,
            "x": x,
            "y": y,
            "w": w,
            "h": h,
            "source": raw_text,
            "text": full_tr,
            "lines": tr_lines,
            "kind": mode
        })
        save_items(items[-10:])
    finally:
        for f in (tmp_png, tmp_ppm):
            if os.path.exists(f):
                os.remove(f)

if __name__ == "__main__":
    try:
        open("/tmp/overlay_err.log", "a").write(f"CALL {sys.argv} PATH={os.environ.get('PATH')}
")
    except Exception:
        pass
    cmd = sys.argv[1] if len(sys.argv) > 1 else "translate"
    if cmd == "clear":
        save_items([])
    elif cmd == "remove" and len(sys.argv) > 2:
        target = sys.argv[2]
        save_items([i for i in load_items() if i.get("id") != target])
    elif cmd == "copy" and len(sys.argv) > 2:
        copy_clip(sys.argv[2])
    elif cmd == "sel_translate":
        capture_selection("translate")
    elif cmd == "sel_explain":
        capture_selection("explain")
    elif cmd in ("translate", "explain", "ocr"):
        capture(cmd)
    print(json.dumps(load_items(), ensure_ascii=False))
