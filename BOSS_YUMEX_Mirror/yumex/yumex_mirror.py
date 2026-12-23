"""BOSS YUMEX - wireless Android screen mirroring for the Windows terminal (uses scrcpy)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

BANNER = r"""
  ____   ___  ____ ____   __   ___   _ __  __ _______  __
 | __ ) / _ \/ ___/ ___|  \ \ / / | | |  \/  | ____\ \/ /
 |  _ \| | | \___ \___ \   \ V /| | | | |\/| |  _|  \  /
 | |_) | |_| |___) |__) |   | | | |_| | |  | | |___ /  \
 |____/ \___/|____/____/    |_|  \___/|_|  |_|_____/_/\_\

          W I R E L E S S   S C R E E N   M I R R O R
"""

BASE = Path(__file__).resolve().parent
TOOLS = BASE / "scrcpy"
CONFIG = BASE / "config.json"
API = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"

PRESETS = {
    "1": ("Balanced", ["--max-size=1280", "--video-bit-rate=8M", "--max-fps=60"]),
    "2": ("Low lag / weak Wi-Fi", ["--max-size=800", "--video-bit-rate=2M", "--max-fps=30"]),
    "3": ("High quality", ["--video-bit-rate=16M"]),
}


def show_banner():
    os.system("cls" if os.name == "nt" else "clear")
    colors = (51, 45, 39, 33, 99, 135, 171, 207, 201)
    for number, line in enumerate(BANNER.strip("\n").splitlines()):
        print(f"\033[1;38;5;{colors[number % len(colors)]}m{line}\033[0m")
        time.sleep(0.06)


def loading(text):
    for step in range(21):
        bar = "#" * step + "-" * (20 - step)
        print(f"\r\033[92m[{bar}] {step * 5:3d}%\033[0m {text}", end="", flush=True)
        time.sleep(0.02)
    print()


def status(adb):
    ready = devices(adb)
    if not ready:
        print("\033[91m (x) No phone connected\033[0m")
        return
    model = run(adb, "-s", ready[0], "shell", "getprop", "ro.product.model")
    level = re.search(r"level: (\d+)", run(adb, "-s", ready[0], "shell", "dumpsys", "battery"))
    battery = f" | Battery {level[1]}%" if level else ""
    print(f"\033[92m (*) {model}{battery}\033[0m")


def screenshot(adb):
    ready = devices(adb)
    if not ready:
        print("[!] No device connected.")
        return
    target = BASE / time.strftime("screenshot_%Y%m%d_%H%M%S.png")
    saved = False
    try:
        with target.open("wb") as file:
            result = subprocess.run([adb, "-s", ready[0], "exec-out", "screencap", "-p"],
                                    stdout=file, timeout=30)
        saved = not result.returncode and target.stat().st_size > 0
    finally:
        if not saved:
            target.unlink(missing_ok=True)
    print("[+] Saved " + target.name if saved else "[!] Screenshot failed.")


def find_tool(name):
    """Look in the local scrcpy folder first, then in PATH."""
    exe = name + (".exe" if os.name == "nt" else "")
    if TOOLS.is_dir():
        for path in TOOLS.rglob(exe):
            return str(path)
    return shutil.which(name)


def install_scrcpy():
    print("[*] scrcpy not found. Downloading the official release from GitHub...")
    with urllib.request.urlopen(API, timeout=30) as reply:
        release = json.load(reply)
    arch = "win64" if sys.maxsize > 2**32 else "win32"
    asset = next((a for a in release["assets"]
                  if a["name"].startswith(f"scrcpy-{arch}-") and a["name"].endswith(".zip")), None)
    if asset is None:
        raise RuntimeError("No Windows package in the latest release.")
    TOOLS.mkdir(exist_ok=True)
    archive = TOOLS / asset["name"]
    urllib.request.urlretrieve(asset["browser_download_url"], archive)
    digest = asset.get("digest") or ""
    if digest.startswith("sha256:"):
        if hashlib.sha256(archive.read_bytes()).hexdigest() != digest[7:]:
            archive.unlink()
            raise RuntimeError("Download is corrupted (checksum mismatch). Try again.")
    with zipfile.ZipFile(archive) as z:
        z.extractall(TOOLS)
    archive.unlink()
    print("[+] Installed", release["tag_name"])


def run(adb, *args, timeout=30):
    try:
        result = subprocess.run([adb, *args], capture_output=True, text=True,
                                errors="replace", timeout=timeout)
        return (result.stdout + result.stderr).strip()
    except subprocess.TimeoutExpired:
        return "error: timed out"


def devices(adb):
    """Return serials of devices that are ready."""
    found = []
    for line in run(adb, "devices").splitlines():
        parts = line.split("\t")
        if len(parts) == 2:
            if parts[1] == "device":
                found.append(parts[0])
            else:
                print(f"[!] {parts[0]} is {parts[1]} (check the phone screen)")
    return found


def valid_address(text):
    match = re.fullmatch(r"(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})", text)
    if not match:
        return False
    return all(int(n) <= 255 for n in match[1].split(".")) and 0 < int(match[2]) <= 65535


def ask_address(prompt):
    while True:
        text = input(prompt).strip()
        if not text or valid_address(text):
            return text
        print("[!] Use the format IP:PORT, for example 192.168.1.5:37123")


def save_address(address):
    try:
        CONFIG.write_text(json.dumps({"address": address}))
    except OSError:
        print("[!] Could not save the address.")


def load_address():
    try:
        return json.loads(CONFIG.read_text()).get("address", "")
    except (OSError, ValueError, AttributeError):
        return ""


def connect(adb, address):
    output = run(adb, "connect", address)
    print(output)
    if "connected to" in output and address in devices(adb):
        save_address(address)
        return True
    print("[!] Connection failed. Same Wi-Fi? Is the port still the same?")
    return False


def pair(adb):
    print("\nPhone: Settings > Developer options > Wireless debugging >")
    print("       Pair device with pairing code")
    address = ask_address("Pairing IP:PORT (blank = cancel): ")
    if not address:
        return
    code = input("6-digit code: ").strip()
    output = run(adb, "pair", address, code)
    print(output)
    if "Successfully paired" in output:
        print("\nNow use the IP:PORT on the MAIN Wireless debugging screen")
        print("(it is different from the pairing port).")
        target = ask_address("Connect IP:PORT: ")
        if target:
            connect(adb, target)


def usb_setup(adb):
    input("\nPlug in the phone by USB, allow USB debugging, then press Enter...")
    usb = [s for s in devices(adb) if ":" not in s and "._adb" not in s]
    if not usb:
        print("[!] No USB device found.")
        return
    serial = usb[0]
    route = run(adb, "-s", serial, "shell", "ip", "route")
    match = re.search(r"dev wlan\d+.*?src (\d+\.\d+\.\d+\.\d+)", route)
    if not match:
        print("[!] Phone is not on Wi-Fi.")
        return
    print(run(adb, "-s", serial, "tcpip", "5555"))
    input("Unplug the cable, then press Enter...")
    connect(adb, f"{match[1]}:5555")


def auto_connect(adb):
    saved = load_address()
    if saved and connect(adb, saved):
        return
    print("[*] Searching the network...")
    found = re.findall(r"_adb-tls-connect\._tcp\.?\s+(\S+:\d+)",
                       run(adb, "mdns", "services"))
    if not any(connect(adb, address) for address in found):
        print("[!] Nothing found. If already paired, type the address from the")
        print("    Wireless debugging screen. New phone? Use option 2.")
        target = ask_address("Connect IP:PORT (blank = cancel): ")
        if target:
            connect(adb, target)


def mirror(adb, scrcpy, record=False):
    ready = devices(adb)
    if not ready:
        print("[!] No device connected.")
        return
    wireless = [s for s in ready if ":" in s or "._adb" in s]
    choices = wireless or ready
    serial = choices[0]
    if len(choices) > 1:
        for number, name in enumerate(choices, 1):
            print(f"  {number}. {name}")
        pick = input("Which device? ").strip()
        if not (pick.isdigit() and 1 <= int(pick) <= len(choices)):
            print("[!] Invalid choice.")
            return
        serial = choices[int(pick) - 1]
    for key, (name, _) in PRESETS.items():
        print(f"  {key}. {name}")
    flags = PRESETS.get(input("Quality [1]: ").strip(), PRESETS["1"])[1]
    command = [scrcpy, "-s", serial, "--window-title=BOSS YUMEX", "--stay-awake", *flags]
    if input("Turn phone screen off while mirroring? [y/N]: ").strip().lower() == "y":
        command.append("--turn-screen-off")
    if record:
        video = BASE / time.strftime("record_%Y%m%d_%H%M%S.mp4")
        command.append(f"--record={video}")
        print("[*] Recording to", video.name)
    loading("Starting mirror")
    print("[*] Mirroring. Close the window to return to the menu.")
    code = subprocess.run(command, env={**os.environ, "ADB": adb}).returncode
    if code:
        print(f"[!] scrcpy stopped with code {code}. See the message above.")


def main():
    os.system("")  # enables colours in older Windows consoles
    show_banner()
    if not find_tool("scrcpy") or not find_tool("adb"):
        if os.name != "nt":
            raise RuntimeError("Install scrcpy and adb first.")
        install_scrcpy()
    adb, scrcpy = find_tool("adb"), find_tool("scrcpy")
    if not adb or not scrcpy:
        raise RuntimeError("scrcpy or adb is still missing.")
    loading("Starting ADB engine")
    subprocess.run([adb, "start-server"], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=60)
    actions = {
        "1": lambda: auto_connect(adb),
        "2": lambda: pair(adb),
        "3": lambda: usb_setup(adb),
        "4": lambda: mirror(adb, scrcpy),
        "5": lambda: print("\n".join(devices(adb)) or "No devices."),
        "6": lambda: print(run(adb, "disconnect")),
        "7": lambda: mirror(adb, scrcpy, record=True),
        "8": lambda: screenshot(adb),
        "9": show_banner,
    }
    while True:
        print("\n\033[95m+============[ BOSS YUMEX ]============+\033[0m")
        status(adb)
        print(" 1. Auto connect\n 2. Pair new phone (Android 11+)\n"
              " 3. USB one-time setup (Android 10 or older)\n 4. START MIRRORING\n"
              " 5. Show devices\n 6. Disconnect\n 7. Mirror + RECORD video\n 8. Screenshot\n 9. Redraw banner\n 0. Exit")
        choice = input("Choose: ").strip()
        if choice == "0":
            return
        try:
            actions.get(choice, lambda: print("[!] Invalid choice."))()
        except (OSError, subprocess.SubprocessError) as error:
            print(f"[!] That action failed: {error}")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nBye!")
    except Exception as error:
        print(f"\n[ERROR] {error}")
        sys.exit(1)
