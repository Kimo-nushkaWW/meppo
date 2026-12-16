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

def get_brightness():
    if not shutil.which("brightnessctl"):
        return 100
    try:
        cur = int(subprocess.check_output(["brightnessctl", "get"], text=True).strip())
        mx = int(subprocess.check_output(["brightnessctl", "max"], text=True).strip())
        return max(1, min(100, round(cur * 100 / max(1, mx))))
    except Exception:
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
        if shutil.which("brightnessctl"):
            subprocess.run(["brightnessctl", "set", f"{val}%"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif cmd == "set-profile" and len(sys.argv) > 2:
        prof = sys.argv[2]
        if prof in ("power-saver", "balanced", "performance") and shutil.which("powerprofilesctl"):
            subprocess.run(["powerprofilesctl", "set", prof], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    status()
