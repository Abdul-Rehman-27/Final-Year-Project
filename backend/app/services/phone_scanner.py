"""Phone-as-scanner relay for the reception QR screen.

A receptionist pairs a phone (opened over a USB cable with `adb reverse`) with the scan page. The phone only relays the
text of the QR codes it reads; the check-in itself is still done by the receptionist's own browser with their login.
Sessions live in memory (one API process), which is enough: a restart just means pairing again."""
import secrets
import threading
import time
from dataclasses import dataclass, field

SESSION_TTL = 12 * 3600        # a pairing lives at most one shift
RECEPTION_GONE_AFTER = 600     # no poll from the reception page for this long -> pairing is dropped
ONLINE_WINDOW = 8              # "online" = seen within this many seconds
BRIDGE_ONLINE_WINDOW = 12      # the helper syncs every 2 s
MAX_QUEUED = 50                # unread codes kept per session
MAX_CODE_LEN = 200


@dataclass
class Session:
    id: str
    secret: str
    user_id: int
    created: float
    reception_seen: float
    phone_seen: float = 0.0
    seq: int = 0
    codes: list = field(default_factory=list)      # [(seq, text)]
    launch: bool = False                           # receptionist pressed "Open on phone": the helper should open the page now


class PhoneScannerHub:
    def __init__(self):
        self._lock = threading.Lock()
        self._by_id: dict[str, Session] = {}
        self._by_secret: dict[str, Session] = {}
        self._bridge_seen = 0.0                      # last sync from tools/phone_bridge.py
        self._bridge = {"adb": False, "devices": []}  # what the helper reported: adb found?, [{serial, state, model}]

    def _alive(self, s: Session, now: float) -> bool:
        return now - s.created < SESSION_TTL and now - s.reception_seen < RECEPTION_GONE_AFTER

    def _drop(self, s: Session) -> None:
        self._by_id.pop(s.id, None)
        self._by_secret.pop(s.secret, None)

    def _purge(self, now: float) -> None:
        for s in [s for s in self._by_id.values() if not self._alive(s, now)]:
            self._drop(s)

    def open(self, user_id: int) -> Session:
        """The receptionist's active pairing, or a new one. Reusing it keeps the phone connected across page reloads."""
        now = time.time()
        with self._lock:
            self._purge(now)
            for s in self._by_id.values():
                if s.user_id == user_id:
                    s.reception_seen = now
                    return s
            s = Session(secrets.token_urlsafe(8), secrets.token_urlsafe(24), user_id, now, now)
            self._by_id[s.id] = s
            self._by_secret[s.secret] = s
            return s

    def poll(self, session_id: str, user_id: int, after: int):
        """Reception side: codes newer than `after`. None when the session is gone or belongs to someone else."""
        now = time.time()
        with self._lock:
            self._purge(now)
            s = self._by_id.get(session_id)
            if not s or s.user_id != user_id:
                return None
            s.reception_seen = now
            s.codes = [c for c in s.codes if c[0] > after]       # whatever the page has acknowledged is forgotten
            return {"phone_online": now - s.phone_seen < ONLINE_WINDOW, "bridge": self._bridge_view(now), "codes": [{"seq": q, "code": c} for q, c in s.codes], "last_seq": s.seq}

    def _bridge_view(self, now: float) -> dict:
        """What the reception screen shows about the helper: not running / adb missing / no phone / unauthorized / ready."""
        if now - self._bridge_seen >= BRIDGE_ONLINE_WINDOW:
            return {"running": False, "adb": False, "phone": "none"}
        states = [d.get("state") for d in self._bridge["devices"]]
        phone = "ready" if "device" in states else "unauthorized" if "unauthorized" in states else "no_permissions" if "no_permissions" in states else "none"
        return {"running": True, "adb": self._bridge["adb"], "phone": phone}

    def request_launch(self, session_id: str, user_id: int) -> bool:
        with self._lock:
            s = self._by_id.get(session_id)
            if not s or s.user_id != user_id:
                return False
            s.launch = True
            return True

    def bridge_sync(self, adb: bool, devices: list) -> list:
        """Helper heartbeat. Stores what it sees and returns the pairings a phone could be opened for."""
        now = time.time()
        with self._lock:
            self._purge(now)
            self._bridge_seen = now
            self._bridge = {"adb": bool(adb), "devices": [{"serial": str(d.get("serial", ""))[:80], "state": str(d.get("state", ""))[:30], "model": str(d.get("model", ""))[:60]} for d in devices[:10]]}
            return [{"id": s.id, "secret": s.secret, "launch": s.launch, "phone_online": now - s.phone_seen < ONLINE_WINDOW}
                    for s in self._by_id.values() if now - s.reception_seen < ONLINE_WINDOW]

    def bridge_launched(self, session_id: str) -> None:
        with self._lock:
            s = self._by_id.get(session_id)
            if s:
                s.launch = False

    def close(self, session_id: str, user_id: int) -> bool:
        with self._lock:
            s = self._by_id.get(session_id)
            if not s or s.user_id != user_id:
                return False
            self._drop(s)
            return True

    def phone_status(self, secret: str):
        """Phone side heartbeat. None when the pairing is gone."""
        now = time.time()
        with self._lock:
            self._purge(now)
            s = self._by_secret.get(secret)
            if not s:
                return None
            s.phone_seen = now
            return {"reception_online": now - s.reception_seen < ONLINE_WINDOW}

    def push(self, secret: str, code: str):
        """Phone side: queue one scanned code. None when the pairing is gone."""
        now = time.time()
        text = code.strip()[:MAX_CODE_LEN]
        with self._lock:
            self._purge(now)
            s = self._by_secret.get(secret)
            if not s:
                return None
            s.phone_seen = now
            if text:
                s.seq += 1
                s.codes.append((s.seq, text))
                del s.codes[:-MAX_QUEUED]
            return {"seq": s.seq, "reception_online": now - s.reception_seen < ONLINE_WINDOW}


hub = PhoneScannerHub()
