import json, os, shutil, subprocess, sys

os.environ["PATH"] = "/run/current-system/sw/bin:/etc/profiles/per-user/kimo/bin:" + os.environ.get("PATH", "")

def status():
    res = {"wifi_on": False, "wifi_name": "Off", "wifi_list": [], "bt_on": False, "bt_name": "Off", "bt_list": []}
    if shutil.which("nmcli"):
        radio = subprocess.run(["nmcli", "radio", "wifi"], capture_output=True, text=True).stdout.strip()
        res["wifi_on"] = (radio == "enabled")
        out = subprocess.run(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi"], capture_output=True, text=True).stdout
        seen = set()
        for l in out.splitlines():
            p = l.split(":")
            if len(p) >= 3 and p[1] and p[1] not in seen:
                seen.add(p[1])
                act = (p[0] == "yes")
                if act:
                    res["wifi_name"] = p[1]
                res["wifi_list"].append({"ssid": p[1], "signal": p[2], "active": act})
        if res["wifi_on"] and res["wifi_name"] == "Off":
            res["wifi_name"] = "On"
    if shutil.which("bluetoothctl"):
        show = subprocess.run(["bluetoothctl", "show"], capture_output=True, text=True).stdout
        res["bt_on"] = ("Powered: yes" in show)
        devs = subprocess.run(["bluetoothctl", "devices"], capture_output=True, text=True).stdout
        conn_names = []
        for l in devs.splitlines():
            parts = l.split(" ", 2)
            if len(parts) == 3 and parts[0] == "Device":
                mac, name = parts[1], parts[2]
                info = subprocess.run(["bluetoothctl", "info", mac], capture_output=True, text=True).stdout
                is_c = ("Connected: yes" in info)
                if is_c:
                    conn_names.append(name)
                res["bt_list"].append({"mac": mac, "name": name, "connected": is_c})
        res["bt_name"] = conn_names[0] if conn_names else ("On" if res["bt_on"] else "Off")
    print(json.dumps(res))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "wifi-toggle":
        st = subprocess.run(["nmcli", "radio", "wifi"], capture_output=True, text=True).stdout.strip()
        subprocess.run(["nmcli", "radio", "wifi", "off" if st == "enabled" else "on"])
    elif cmd == "wifi-connect" and len(sys.argv) > 2:
        subprocess.run(["nmcli", "dev", "wifi", "connect", sys.argv[2]])
    elif cmd == "bt-toggle":
        sh = subprocess.run(["bluetoothctl", "show"], capture_output=True, text=True).stdout
        subprocess.run(["bluetoothctl", "power", "off" if "Powered: yes" in sh else "on"])
    elif cmd == "bt-connect" and len(sys.argv) > 2:
        subprocess.run(["bluetoothctl", "connect", sys.argv[2]])
    elif cmd == "bt-disconnect" and len(sys.argv) > 2:
        subprocess.run(["bluetoothctl", "disconnect", sys.argv[2]])
    status()
