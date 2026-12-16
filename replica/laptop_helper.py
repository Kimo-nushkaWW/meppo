import glob, json, os, shutil, subprocess, sys

os.environ["PATH"] = "/run/current-system/sw/bin:/etc/profiles/per-user/kimo/bin:" + os.environ.get("PATH", "")

def get_battery():
    bats = sorted(glob.glob("/sys/class/power_supply/BAT*"))
    if not bats:
        return False, 100, "Unknown"
    b = bats[0]
    try:
        cap = int(open(os.path.join(b, "capacity")).read().strip())
    except Exception:
        cap = 100
    try:
        st = open(os.path.join(b, "status")).read().strip()
    except Exception:
        st = "Unknown"
    return True, max(0, min(100, cap)), st

def find_backlight():
    bls = sorted(glob.glob("/sys/class/backlight/*"))
    if not bls:
        return None
    for b in bls:
        if "amdgpu" in os.path.basename(b) or "intel" in os.path.basename(b):
            return b
    return bls[0]

def get_brightness():
    bl = find_backlight()
    if bl:
        try:
            cur = int(open(os.path.join(bl, "brightness")).read().strip())
            mx = int(open(os.path.join(bl, "max_brightness")).read().strip())
            if mx > 0:
                return max(1, min(100, round(cur * 100 / mx)))
        except Exception:
            pass
    if shutil.which("brightnessctl"):
        try:
            out = subprocess.check_output(["brightnessctl", "-m"], text=True).strip().splitlines()[0]
            pct = int(out.split(",")[3].rstrip("%"))
            return max(1, min(100, pct))
        except Exception:
            pass
    return 100

def get_profile():
    if not shutil.which("powerprofilesctl"):
        return "balanced"
    try:
        return subprocess.check_output(["powerprofilesctl", "get"], text=True).strip()
    except Exception:
        return "balanced"

def status():
    has_bat, pct, st = get_battery()
    print(json.dumps({
        "has_battery": has_bat,
        "battery_percent": pct,
        "battery_status": st,
        "brightness": get_brightness(),
        "power_profile": get_profile()
    }))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "set-brightness" and len(sys.argv) > 2:
        val = max(5, min(100, int(float(sys.argv[2]))))
        bl = find_backlight()
        if shutil.which("brightnessctl"):
            args = ["brightnessctl"]
            if bl:
                args += ["-d", os.path.basename(bl)]
            args += ["set", f"{val}%"]
            subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif cmd == "set-profile" and len(sys.argv) > 2:
        prof = sys.argv[2]
        if prof in ("power-saver", "balanced", "performance") and shutil.which("powerprofilesctl"):
            subprocess.run(["powerprofilesctl", "set", prof], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    status()
