import glob, json, os, shutil, subprocess, sys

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
            out = subprocess.check_output(["brightnessctl", "-m"], text=True, timeout=3).strip().splitlines()[0]
            pct = int(out.split(",")[3].rstrip("%"))
            return max(1, min(100, pct))
        except Exception:
            pass
    return 100

def _ppctl() -> str | None:
    found = shutil.which("powerprofilesctl")
    if found:
        return found
    for d in os.environ.get("REPLICA_BIN_PATH", "").split(":"):
        cand = os.path.join(d, "powerprofilesctl")
        if d and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None

def get_profile():
    pp = _ppctl()
    if not pp:
        return "balanced"
    try:
        return subprocess.check_output([pp, "get"], text=True, timeout=3).strip()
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
            subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    elif cmd == "set-profile" and len(sys.argv) > 2:
        prof = sys.argv[2]
        if prof in ("power-saver", "balanced", "performance") and shutil.which("powerprofilesctl"):
            res = subprocess.run(["powerprofilesctl", "set", prof], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
            if res.returncode != 0:
                sys.stderr.write(f"Failed to set power profile to {prof}\n")
