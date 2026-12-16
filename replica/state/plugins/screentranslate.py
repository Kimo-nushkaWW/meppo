import glob
import os
import re
import shutil
import subprocess
import tempfile
import json
import urllib.request
import urllib.parse

os.environ["PATH"] = (
    "/etc/profiles/per-user/kimo/bin:/run/current-system/sw/bin:"
    + os.path.expanduser("~/.nix-profile/bin:")
    + os.path.expanduser("~/.local/state/nix/profiles/home-manager/home-path/bin:")
    + os.environ.get("PATH", "")
)

def _ensure_wayland_env() -> dict:
    env = os.environ.copy()
    runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    env["XDG_RUNTIME_DIR"] = runtime_dir
    if not env.get("WAYLAND_DISPLAY"):
        socks = sorted(glob.glob(os.path.join(runtime_dir, "wayland-[0-9]*")))
        socks = [s for s in socks if not s.endswith(".lock")]
        if socks:
            env["WAYLAND_DISPLAY"] = os.path.basename(socks[0])
    return env

def _translate_text(text: str) -> str:
    try:
        url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=ru&dt=t&q=" + urllib.parse.quote(text)
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode())
            return "".join([part[0] for part in data[0] if part[0]])
    except Exception as e:
        return f"[Ошибка перевода: {e}]"

def handle(text: str) -> dict | None:
    t = re.sub(r"[^\w\s]", "", text.lower()).strip()
    triggers = {"переведи экран", "перевод экрана", "translate screen", "переведи надпись", "перевести экран"}
    if t in triggers:
        missing = [cmd for cmd in ("slurp", "grim", "tesseract") if not shutil.which(cmd)]
        if missing:
            return {"intent": "reply", "text": f"Не найдены утилиты: {', '.join(missing)}."}

        env = _ensure_wayland_env()
        sel = subprocess.run(["slurp"], capture_output=True, text=True, env=env)
        geom = sel.stdout.strip()
        if sel.returncode != 0 or not geom:
            err = sel.stderr.strip()
            if err and "selection cancelled" not in err.lower():
                return {"intent": "reply", "text": f"Ошибка slurp: {err}"}
            return {"intent": "reply", "text": "Выбор области отменён."}

        try:
            with tempfile.TemporaryDirectory(prefix="replica_ocr_") as tmpdir:
                img_path = os.path.join(tmpdir, "shot.png")
                ocr_base = os.path.join(tmpdir, "out")
                subprocess.run(["grim", "-g", geom, img_path], check=True, env=env)
                subprocess.run(["tesseract", img_path, ocr_base, "-l", "rus+eng"], check=True, env=env)

                with open(ocr_base + ".txt", "r", encoding="utf-8") as f:
                    recognized = " ".join(f.read().split())

                if not recognized:
                    return {"intent": "reply", "text": "Текст на выбранной области не найден."}

                translation = _translate_text(recognized)
                return {"intent": "reply", "text": f"{translation}\n(Оригинал: {recognized})"}
        except Exception as e:
            return {"intent": "reply", "text": f"Ошибка обработки: {e}"}
    return None