"""Start the token meter by itself at sign-in.

    python autostart.py on     add it, and start it now
    python autostart.py off    remove it, and stop it

Windows: the user's "Run" registry key. macOS: a LaunchAgent. Linux: an autostart entry.
"""
import os
import plistlib
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
METER = HERE / "token_meter.py"
URL = "http://127.0.0.1:8787/"
LABEL = "local.claude-token-meter"
RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "Claude Token Meter"


def python():
    """The interpreter to run in the background; pythonw has no console window."""
    windowless = Path(sys.executable).with_name("pythonw.exe")
    return str(windowless if windowless.exists() else sys.executable)


def entry():
    if sys.platform == "win32":  # where a hand-made shortcut would be; replaced by the registry entry
        return Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs/Startup/Claude Token Meter.lnk")
    if sys.platform == "darwin":
        return Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{LABEL}.desktop"


def running():
    try:
        with urllib.request.urlopen(URL, timeout=2) as r:
            return b"/api/data" in r.read()
    except OSError:
        return False


def stop():
    try:
        urllib.request.urlopen(urllib.request.Request(
            URL + "api/stop", data=b"", headers={"X-Token-Meter": "stop"}), timeout=3).close()
    except OSError:
        pass


def on():
    path = entry()
    path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, f'"{python()}" "{METER}" --no-browser')
        if path.exists():
            path.unlink()
    elif sys.platform == "darwin":
        path.write_bytes(plistlib.dumps({
            "Label": LABEL, "RunAtLoad": True, "WorkingDirectory": str(HERE),
            "ProgramArguments": [sys.executable, str(METER), "--no-browser"]}))
    else:
        path.write_text(f'[Desktop Entry]\nType=Application\nName=Claude Token Meter\n'
                        f'Exec="{sys.executable}" "{METER}" --no-browser\n', encoding="utf-8")
    if not running():
        detach = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
                  if sys.platform == "win32" else {"start_new_session": True})
        subprocess.Popen([python(), str(METER), "--no-browser"], cwd=HERE, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detach)
        for _ in range(20):
            time.sleep(0.5)
            if running():
                break
        else:
            raise SystemExit("Added, but the token meter did not start. Run it directly to see the error.")
    print(f"Done. The token meter is running and will start by itself when you sign in.\nOpen: {URL}")
    webbrowser.open(URL)


def off():
    path = entry()
    if path.exists():
        path.unlink()
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, RUN_NAME)
        except FileNotFoundError:
            pass
    stop()
    print("Done. The token meter is stopped and will no longer start by itself.")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action not in ("on", "off"):
        raise SystemExit(__doc__)
    on() if action == "on" else off()
