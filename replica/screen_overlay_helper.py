import fcntl
import re
import json, os, shutil, subprocess, sys, tempfile, threading, time

try:
    from .atomic_json import atomic_update_json
    from .process_utils import stop_process_group
except ImportError:
    from atomic_json import atomic_update_json
    from process_utils import stop_process_group

STATE_DIR = os.environ.get("REPLICA_STATE_DIR") or os.path.join(
    os.path.expanduser(os.environ.get("XDG_STATE_HOME") or "~/.local/state"), "replica",
)
STATE_FILE = os.path.join(STATE_DIR, "screen_overlays.json")


def executable(name):
    return shutil.which(name, path=os.environ.get("REPLICA_BIN_PATH") or None)

def load_items():
    try:
        with open(STATE_FILE, encoding="utf-8") as source:
            data = json.load(source)
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def update_items(update):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(STATE_FILE + ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return atomic_update_json(STATE_FILE, lambda items: update(items if isinstance(items, list) else [])[-10:], list)


def copy_clip(text):
    command = executable("wl-copy")
    if text and command:
        subprocess.run([command], input=text, text=True, timeout=3)

def sample_bg_color(ppm_path, x, y, w, h):
    try:
        with open(ppm_path, "rb") as f:
            magic = f.readline().strip()
            if magic != b"P6":
                return "#ffffff", "#111318"
            line = f.readline()
            while line.startswith(b"#"):
                line = f.readline()
            img_w, img_h = map(int, line.split())
            f.readline()
            raw = f.read()
        pts = [
            (max(0, x - 3), max(0, y - 3)),
            (min(img_w - 1, x + w + 3), max(0, y - 3)),
            (max(0, x - 3), min(img_h - 1, y + h + 3)),
            (min(img_w - 1, x + w + 3), min(img_h - 1, y + h + 3)),
            (min(img_w - 1, x + w // 2), max(0, y - 2)),
        ]
        rs, gs, bs = [], [], []
        for px, py in pts:
            idx = (py * img_w + px) * 3
            if idx + 2 < len(raw):
                rs.append(raw[idx]); gs.append(raw[idx+1]); bs.append(raw[idx+2])
        if not rs:
            return "#ffffff", "#111318"
        rs.sort(); gs.sort(); bs.sort()
        r, g, b = rs[len(rs)//2], gs[len(gs)//2], bs[len(bs)//2]
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        fg = "#111318" if lum > 140 else "#f8fafc"
        return f"#{r:02x}{g:02x}{b:02x}", fg
    except Exception:
        return "#ffffff", "#111318"

def ocr_lines_with_boxes(ppm_path, scale=2, langs="eng"):
    command = executable("tesseract")
    if not command:
        return []
    r = subprocess.run([command, ppm_path, "stdout", "-l", langs, "--psm", "6", "tsv"], capture_output=True, text=True, check=True, timeout=20)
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
        if not word or conf < 30:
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
        txt = re.sub(r"(^|\s)\|(?=\s|$)", r"\1I", " ".join(g["words"]))
        lx = int(g["x1"] / scale)
        ly = int(g["y1"] / scale)
        lw = max(20, int((g["x2"] - g["x1"]) / scale))
        lh = max(14, int((g["y2"] - g["y1"]) / scale))
        bg, fg = sample_bg_color(ppm_path, g["x1"], g["y1"], g["x2"] - g["x1"], g["y2"] - g["y1"])
        lines.append({"text": txt, "x": lx, "y": ly, "w": lw, "h": lh, "bg": bg, "fg": fg})
    return lines

def ask_cloud_llm(sys_msg, prompt, cancel_event=None):
    try:
        try:
            from . import architect_engine
        except ImportError:
            import architect_engine
        providers = architect_engine._get_cloud_providers()
        if not providers:
            return ""
        active_cancel = cancel_event or threading.Event()
        raw, _, _ = architect_engine._request_cloud_pool(
            [{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}],
            0.1, providers, 0, active_cancel, max_wait_rounds=1,
        )
        return raw.strip() if raw else ""
    except Exception:
        return ""

def translate_whole_paragraph(text):
    trans = executable("trans")
    if trans:
        try:
            r = subprocess.run([trans, "-brief", "en:ru", text], capture_output=True, text=True, timeout=8)
            cand = " ".join(r.stdout.strip().split())
            if cand and cand.lower() != text.lower():
                return cand
        except Exception:
            pass
    llm = ask_cloud_llm(
        "Ты профессиональный переводчик с английского на русский. Переведи связный текст целиком на естественный русский язык. Выведи ТОЛЬКО перевод без кавычек и пояснений.",
        text
    )
    return " ".join(llm.split()) if llm else text

def split_translation_across_lines(lines, full_translation):
    if not lines:
        return []
    words = full_translation.split()
    if not words:
        return [dict(ln, source=ln["text"], translated=ln["text"]) for ln in lines]
    weights = [max(1, len(ln["text"])) for ln in lines]
    total_w = sum(weights)
    res = []
    cursor = 0
    n_words = len(words)
    for i, ln in enumerate(lines):
        if i == len(lines) - 1:
            chunk = words[cursor:]
        else:
            take = max(1, round(n_words * (weights[i] / total_w)))
            chunk = words[cursor:cursor + take]
            cursor += take
        tr_line = " ".join(chunk) if chunk else ""
        item = dict(ln)
        item["source"] = ln["text"]
        item["translated"] = tr_line
        res.append(item)
    return res

def explain_text(text):
    if not text:
        return "Текст не распознан"
    llm = ask_cloud_llm("Кратко и понятно объясни по-русски смысл этого текста, кода или ошибки (2-4 предложения).", text)
    return llm if llm else text

def read_primary_selection():
    command = executable("wl-paste")
    if not command:
        return ""
    try:
        result = subprocess.run([command, "--primary", "--no-newline"], capture_output=True, text=True, timeout=2)
        return result.stdout.strip() if result.returncode == 0 else ""
    except Exception:
        return ""

def _niri_json(action):
    command = executable("niri")
    if not command:
        return None
    try:
        result = subprocess.run(
            [command, "msg", "-j", action], capture_output=True, text=True, check=True, timeout=2,
        )
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _logical_output(data, name=""):
    if not isinstance(data, dict) or not isinstance(data.get("logical"), dict):
        return None
    logical = data["logical"]
    try:
        output = {"name": data.get("name") or name, **{key: int(logical[key]) for key in ("x", "y", "width", "height")}}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return output if output["name"] and output["width"] > 0 and output["height"] > 0 else None


def focused_output():
    return _logical_output(_niri_json("focused-output"))


def output_selection(x, y, w, h):
    outputs = _niri_json("outputs")
    matches = []
    if isinstance(outputs, dict):
        for name, data in outputs.items():
            output = _logical_output(data, name)
            if not output:
                continue
            left, top = max(x, output["x"]), max(y, output["y"])
            width = min(x + w, output["x"] + output["width"]) - left
            height = min(y + h, output["y"] + output["height"]) - top
            if width >= 8 and height >= 8:
                matches.append((width * height, (left, top, width, height, name)))
    return max(matches, default=(0, None))[1]


def selection_overlay(mode, text, output):
    if mode == "translate":
        body = translate_whole_paragraph(" ".join(text.split()))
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
    output = focused_output()
    if selection and output:
        item = selection_overlay(mode, selection, output)
        update_items(lambda items: items + [item])

def capture(mode="translate"):
    slurp = executable("slurp")
    grim = executable("grim")
    if not slurp or not grim:
        return
    selector = subprocess.Popen(
        [slurp, "-f", "%x %y %w %h"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=True,
    )
    try:
        stdout, _ = selector.communicate(timeout=120)
    except subprocess.TimeoutExpired:
        stop_process_group(selector)
        return
    sel = subprocess.CompletedProcess(selector.args, selector.returncode, stdout, "")
    if sel.returncode != 0 or not sel.stdout.strip():
        return
    parts = sel.stdout.strip().split()
    if len(parts) != 4:
        return
    selection = output_selection(*map(int, parts))
    if selection is None:
        return
    x, y, w, h, screen = selection
    with tempfile.TemporaryDirectory(prefix="replica-overlay-") as directory:
        ppm_path = os.path.join(directory, "capture.ppm")
        scale = 2
        subprocess.run([grim, "-t", "ppm", "-s", str(scale), "-g", f"{x},{y} {w}x{h}", ppm_path], check=True, timeout=5)
        langs = "eng" if mode == "translate" else "eng+rus"
        lines = ocr_lines_with_boxes(ppm_path, scale=scale, langs=langs)
        raw_text = "\n".join(ln["text"] for ln in lines)
        if mode == "translate":
            joined_src = " ".join(ln["text"] for ln in lines)
            full_tr = translate_whole_paragraph(joined_src) if joined_src else "Текст не распознан"
            tr_lines = split_translation_across_lines(lines, full_tr) if lines else [{"x": 8, "y": 8, "w": max(160, w - 16), "h": 24, "bg": "#181a20", "fg": "#f1f5f9", "source": "", "translated": "Текст не распознан"}]
        elif mode == "ocr":
            tr_lines = []
            full_tr = raw_text if raw_text else "Текст не распознан"
            copy_clip(raw_text)
        else:
            tr_lines = []
            full_tr = explain_text(raw_text)
        item = {
            "id": f"ov_{os.getpid()}_{time.time_ns()}",
            "x": x, "y": y, "w": w, "h": h, "screen": screen,
            "source": raw_text, "text": full_tr, "lines": tr_lines, "kind": mode,
        }
        update_items(lambda items: items + [item])

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "translate"
    if cmd == "clear":
        update_items(lambda items: [])
    elif cmd == "remove" and len(sys.argv) > 2:
        target = sys.argv[2]
        update_items(lambda items: [i for i in items if i.get("id") != target])
    elif cmd == "copy" and len(sys.argv) > 2:
        copy_clip(sys.argv[2])
    elif cmd == "sel_translate":
        capture_selection("translate")
    elif cmd == "sel_explain":
        capture_selection("explain")
    elif cmd in ("translate", "explain", "ocr"):
        capture(cmd)
    print(json.dumps(load_items(), ensure_ascii=False))
