import json, shutil, subprocess, sys

def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""

def status():
    res = {"wifi_on": False, "wifi_name": "Off", "wifi_list": [], "bt_on": False, "bt_name": "Off", "bt_list": []}
    if shutil.which("nmcli"):
        radio = run(["nmcli", "radio", "wifi"]).strip()
        res["wifi_on"] = (radio == "enabled")
        active_ssid = ""
        devs = run(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "dev"])
        for l in devs.splitlines():
            parts = l.split(":", 2)
            if len(parts) == 3 and parts[0] == "wifi" and parts[1] == "connected" and parts[2]:
                active_ssid = parts[2]
                break
        known = {l.strip() for l in run(["nmcli", "-t", "-f", "NAME", "con", "show"]).splitlines()}
        out = run(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "no"])
        seen = set()
        for l in out.splitlines():
            p = l.split(":")
            if len(p) >= 4 and p[1] and p[1] not in seen:
                ssid = p[1]
                seen.add(ssid)
                act = (p[0] == "yes") or (ssid == active_ssid)
                if act and not active_ssid:
                    active_ssid = ssid
                res["wifi_list"].append({
                    "ssid": ssid, 
                    "signal": p[2], 
                    "active": act, 
                    "secure": bool(p[3].strip() and p[3].strip() != "--"),
                    "known": ssid in known
                })
        if active_ssid and active_ssid not in seen:
            res["wifi_list"].insert(0, {"ssid": active_ssid, "signal": "100", "active": True, "secure": False, "known": True})
        if res["wifi_on"]:
            res["wifi_name"] = active_ssid if active_ssid else "Disconnected"
    if shutil.which("bluetoothctl"):
        show = run(["bluetoothctl", "show"])
        res["bt_on"] = ("Powered: yes" in show)
        devs = run(["bluetoothctl", "devices"])
        conn_names = []
        for l in devs.splitlines():
            parts = l.split(" ", 2)
            if len(parts) == 3 and parts[0] == "Device":
                mac, name = parts[1], parts[2]
                info = run(["bluetoothctl", "info", mac])
                is_c = ("Connected: yes" in info)
                if is_c:
                    conn_names.append(name)
                res["bt_list"].append({"mac": mac, "name": name, "connected": is_c})
        res["bt_list"].sort(key=lambda x: not x["connected"])
        res["bt_name"] = ", ".join(conn_names) if conn_names else ("No device" if res["bt_on"] else "Off")
    print(json.dumps(res))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "wifi-toggle":
        st = run(["nmcli", "radio", "wifi"]).strip()
        if st != "enabled" and shutil.which("rfkill"):
            run(["rfkill", "unblock", "wifi"])
        run(["nmcli", "radio", "wifi", "off" if st == "enabled" else "on"])
    elif cmd == "wifi-connect" and len(sys.argv) > 2:
        ssid = sys.argv[2]
        password = sys.stdin.readline().rstrip("\r\n") if not sys.stdin.isatty() else None
        if password:
            run(["nmcli", "dev", "wifi", "connect", ssid, "password", password])
        else:
            r = subprocess.run(["nmcli", "connection", "up", ssid], capture_output=True, text=True, timeout=15)
            if r.returncode != 0:
                run(["nmcli", "dev", "wifi", "connect", ssid])
    elif cmd == "bt-toggle":
        sh = run(["bluetoothctl", "show"])
        if "Powered: yes" not in sh:
            if shutil.which("rfkill"):
                run(["rfkill", "unblock", "bluetooth"])
            run(["bluetoothctl", "power", "on"])
        else:
            run(["bluetoothctl", "power", "off"])
    elif cmd == "bt-connect" and len(sys.argv) > 2:
        run(["bluetoothctl", "connect", sys.argv[2]])
    elif cmd == "bt-disconnect" and len(sys.argv) > 2:
        run(["bluetoothctl", "disconnect", sys.argv[2]])
    status()
