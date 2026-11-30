#!/usr/bin/env python3
"""CityHospital phone bridge: runs on the reception PC (outside Docker) and does the USB part of "scan with a phone" by itself.

Every 2 seconds it
  1. looks for Android phones on USB (`adb devices`),
  2. runs `adb reverse` for the web (5173) and API (8000) ports so the phone can open http://localhost:5173,
  3. opens the scanner page on the phone with the current pairing link when the receptionist has the Phone source open,
  4. reports what it sees to the API, so the Scan QR screen can say "Plug in the phone" / "Allow USB debugging" / "Phone detected".

Needs only Python 3 (standard library) and adb. If adb is missing it downloads Google's official platform-tools into tools/platform-tools
(disable with --no-download). Reads PHONE_BRIDGE_TOKEN from backend/.env (start.sh creates it). Stop it with Ctrl+C or by killing the process."""
import argparse
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
LOCK_PORT = 47631                # single-instance lock (a second copy exits quietly)
LOOP_SECONDS = 2
REVERSE_RECHECK_SECONDS = 15
LOG_MAX_BYTES = 1_000_000
DEVICE_LINE = re.compile(r"^(\S+)\s+(device|unauthorized|offline|no permissions)\b(.*)$")
MODEL = re.compile(r"model:(\S+)")


def log(message: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {message}", flush=True)


# ---------- settings ----------
def read_token(explicit: str = "") -> str:
    if explicit or os.environ.get("PHONE_BRIDGE_TOKEN"):
        return explicit or os.environ["PHONE_BRIDGE_TOKEN"]
    for name in ("backend/.env", ".env"):
        try:
            for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("PHONE_BRIDGE_TOKEN="):
                    return line.split("=", 1)[1].strip().strip("'\"")
        except OSError:
            continue
    return ""


def ensure_token() -> str:
    """Make sure backend/.env has a PHONE_BRIDGE_TOKEN (start.sh calls this before the containers start). Returns the token."""
    path = ROOT / "backend" / ".env"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    existing = re.search(r"(?m)^PHONE_BRIDGE_TOKEN=(\S+)", text)
    if existing:
        return existing.group(1)
    token = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as out:
        out.write(("" if not text or text.endswith("\n") else "\n") + f"PHONE_BRIDGE_TOKEN={token}\n")
    return token


# ---------- adb ----------
def adb_candidates() -> list[Path]:
    exe = "adb.exe" if os.name == "nt" else "adb"
    home = Path.home()
    dirs = [Path(os.environ[k]) / "platform-tools" for k in ("ANDROID_HOME", "ANDROID_SDK_ROOT") if os.environ.get(k)]
    dirs += [home / "Android/Sdk/platform-tools", Path("/usr/lib/android-sdk/platform-tools"), Path("/opt/android-sdk/platform-tools"),
             home / "Library/Android/sdk/platform-tools", TOOLS / "platform-tools"]
    if os.environ.get("LOCALAPPDATA"):
        dirs.append(Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk/platform-tools")
    return [d / exe for d in dirs]


def find_adb() -> str:
    found = shutil.which("adb")
    if found:
        return found
    return next((str(p) for p in adb_candidates() if p.is_file()), "")


def download_adb() -> str:
    """Official Google platform-tools zip -> tools/platform-tools. Returns the adb path or ''."""
    system = {"Linux": "linux", "Darwin": "darwin", "Windows": "windows"}.get(platform.system())
    if not system:
        return ""
    url = f"https://dl.google.com/android/repository/platform-tools-latest-{system}.zip"
    target = TOOLS / "_platform-tools.zip"
    try:
        log(f"adb not found. Downloading Android platform-tools from {url} ...")
        with urllib.request.urlopen(url, timeout=120) as response, open(target, "wb") as out:
            shutil.copyfileobj(response, out)
        with zipfile.ZipFile(target) as archive:
            archive.extractall(TOOLS)
        for path in (TOOLS / "platform-tools").glob("*"):
            if path.is_file() and os.name != "nt":
                path.chmod(0o755)
        log("platform-tools installed in tools/platform-tools")
    except Exception as error:
        log(f"Could not download platform-tools ({type(error).__name__}). Install adb yourself (Linux: sudo apt install adb) or retry later.")
        return ""
    finally:
        target.unlink(missing_ok=True)
    return find_adb()


class Adb:
    def __init__(self, path: str):
        self.path = path

    def run(self, *args: str, timeout: int = 10) -> tuple[int, str]:
        try:
            done = subprocess.run([self.path, *args], capture_output=True, text=True, timeout=timeout)
            return done.returncode, (done.stdout + done.stderr)
        except (OSError, subprocess.TimeoutExpired) as error:
            return 1, type(error).__name__

    def devices(self) -> list[dict]:
        code, out = self.run("devices", "-l", timeout=20)       # the first call may start the adb server
        if code:
            return []
        found = []
        for line in out.splitlines():
            m = DEVICE_LINE.match(line.strip())
            if m:
                model = MODEL.search(m.group(3))
                found.append({"serial": m.group(1), "state": m.group(2).replace(" ", "_"), "model": model.group(1) if model else ""})
        return found

    def ensure_reverse(self, serial: str, ports: list[int]) -> bool:
        """Forward the phone's localhost:<port> to this PC's. Idempotent; returns True if everything is in place."""
        _, listing = self.run("-s", serial, "reverse", "--list")
        ok = True
        for port in ports:
            if f"tcp:{port} tcp:{port}" in listing:
                continue
            code, out = self.run("-s", serial, "reverse", f"tcp:{port}", f"tcp:{port}")
            if code:
                log(f"adb reverse tcp:{port} failed on {serial}: {out.strip()[:120]}")
                ok = False
        return ok

    def open_page(self, serial: str, url: str) -> bool:
        self.run("-s", serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP")
        code, out = self.run("-s", serial, "shell", f"am start -a android.intent.action.VIEW -d '{url}'")
        return code == 0 and "Error" not in out


# ---------- API ----------
class Api:
    def __init__(self, base: str, token: str):
        self.base, self.token = base.rstrip("/"), token

    def post(self, path: str, body: dict) -> dict:
        request = urllib.request.Request(f"{self.base}/api/v1/phone-bridge{path}", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "X-Bridge-Token": self.token}, method="POST")
        with urllib.request.urlopen(request, timeout=6) as response:
            return json.loads(response.read() or b"{}")


class Bridge:
    def __init__(self, adb: Adb | None, api: Api, web_port: int, api_port: int):
        self.adb, self.api, self.web_port, self.api_port = adb, api, web_port, api_port
        self.reverse_checked: dict[str, float] = {}
        self.launched: set[tuple[str, str]] = set()          # (serial, session id) already opened once
        self.last_message = ""

    def say(self, message: str) -> None:
        if message != self.last_message:       # only state changes reach the log
            self.last_message = message
            log(message)

    def step(self) -> None:
        devices = self.adb.devices() if self.adb else []
        ready = [d["serial"] for d in devices if d["state"] == "device"]
        for serial in list(self.reverse_checked):
            if serial not in ready:                                    # unplugged: forget it, so a re-plug opens the page again
                del self.reverse_checked[serial]
                self.launched = {k for k in self.launched if k[0] != serial}
        now = time.time()
        for serial in ready:
            if now - self.reverse_checked.get(serial, 0) >= REVERSE_RECHECK_SECONDS:
                self.reverse_checked[serial] = now
                self.adb.ensure_reverse(serial, [self.web_port, self.api_port])

        try:
            sessions = self.api.post("/sync", {"adb": bool(self.adb), "devices": devices}).get("sessions", [])
        except urllib.error.HTTPError as error:
            self.say({404: "API says the phone bridge is off: PHONE_BRIDGE_TOKEN is not set for the API. Restart the containers (docker compose up -d).",
                      401: "API rejected the token: PHONE_BRIDGE_TOKEN in backend/.env differs from the one the API runs with. Restart the containers."}.get(error.code, f"API error {error.code}"))
            return
        except (urllib.error.URLError, OSError, ValueError):
            self.say("Waiting for the API (http://localhost:8000) ...")
            return

        label = ", ".join(f"{d['model'] or d['serial']} ({d['state']})" for d in devices) or "no phone on USB"
        self.say(f"Bridge running: {label}")
        for session in sessions:
            wants = session["launch"]
            for serial in ready:
                key = (serial, session["id"])
                first = key not in self.launched
                if wants or (first and not session["phone_online"]):
                    url = f"http://localhost:{self.web_port}/phone-scan#{session['secret']}"
                    ok = self.adb.open_page(serial, url)
                    log(f"Opened the scanner page on {serial}" if ok else f"Could not open the scanner page on {serial}")
                self.launched.add(key)
            if wants:
                self.api.post("/launched", {"id": session["id"]})


# ---------- process ----------
def single_instance():
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        return None
    return lock


def main() -> int:
    parser = argparse.ArgumentParser(description="CityHospital phone bridge (USB phone scanner helper)")
    parser.add_argument("--api", default=os.environ.get("BRIDGE_API_URL", "http://localhost:8000"))
    parser.add_argument("--web-port", type=int, default=5173)
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--token", default="")
    parser.add_argument("--ensure-token", action="store_true", help="create PHONE_BRIDGE_TOKEN in backend/.env if missing, then exit")
    parser.add_argument("--no-download", action="store_true", help="do not download adb when it is missing")
    args = parser.parse_args()

    if args.ensure_token:
        ensure_token()
        return 0
    lock = single_instance()
    if lock is None:
        print("The phone bridge is already running.")
        return 0
    token = read_token(args.token)
    if not token:
        log("PHONE_BRIDGE_TOKEN is missing. Add PHONE_BRIDGE_TOKEN=<any long random text> to backend/.env (start.sh does this), restart the containers, then run this again.")
        return 1

    adb_path = find_adb()
    bridge = Bridge(Adb(adb_path) if adb_path else None, Api(args.api, token), args.web_port, args.api_port)
    next_download = 0.0
    log("Phone bridge started. Plug in an Android phone with USB debugging on.")
    try:
        while True:
            if bridge.adb is None and not args.no_download and time.time() >= next_download:
                path = download_adb()
                bridge.adb = Adb(path) if path else None
                next_download = time.time() + 300
            try:
                bridge.step()
            except Exception as error:               # never die: the next loop tries again
                bridge.say(f"Bridge error: {type(error).__name__}: {str(error)[:100]}")
            time.sleep(LOOP_SECONDS)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
