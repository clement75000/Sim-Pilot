"""Other devices on the local network, such as a tablet beside the simulator. Off until the user turns it on.

A device pairs once with a 6-digit code that only the computer's own page can show. A code works for one device,
for 10 minutes, and dies after 5 wrong tries. The device then holds a long random key as a cookie; only a hash of
it is kept here, so the file can't be used to get in.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import threading
import time

from . import store
from .store import Refused

CODE_LIFE = 600
TRIES = 5
DEFAULT_PORT = 4392


def addresses():
    """This computer's IPv4 addresses on its networks, without loopback and link-local ones. Nothing is sent."""
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # a documentation address: a UDP connect only picks the outgoing interface
            found.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith(("127.", "169.254.", "0.")))


def _hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


def device_name(agent):
    """A short name for a device, from its browser's description."""
    agent = agent or ""
    kind = next((n for p, n in (("iPad", "iPad"), ("iPhone", "iPhone"), ("Android", "Android"), ("Windows", "Windows"), ("Macintosh", "Mac"),
                                ("CrOS", "Chromebook"), ("Linux", "Linux")) if p in agent), "A device")
    browser = next((n for p, n in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("CriOS/", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if p in agent), "")
    if kind == "Android" and "Mobile" not in agent:
        kind = "Android tablet"
    return f"{kind}, {browser}" if browser else kind


class Lan:
    def __init__(self, folder, find=addresses):
        self.path, self.find = os.path.join(folder, "lan.json"), find
        self.lock = threading.Lock()
        self.code = None  # {"digits", "until", "wrong"}: kept in memory only
        self._seen = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            got = {}
        self.state = {"on": bool(got.get("on")), "port": int(got.get("port") or DEFAULT_PORT),
                      "devices": [d for d in got.get("devices", []) if isinstance(d, dict) and re.fullmatch(r"[0-9a-f]{64}", str(d.get("hash")))]}
        self._hosts = (0.0, [])

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        store.write_file(self.path, json.dumps(self.state, indent=1).encode("utf-8"))

    def hosts(self, port):
        """The addresses a device may use, kept for half a minute: an address can change when the network does."""
        at, found = self._hosts
        if time.time() - at > 30:
            found = self.find()
            self._hosts = (time.time(), found)
        return {f"{a}:{port}" for a in found}

    # The code ---------------------------------------------------------------------------------------------
    def new_code(self):
        with self.lock:
            self.code = {"digits": f"{secrets.randbelow(10 ** 6):06d}", "until": time.time() + CODE_LIFE, "wrong": 0}
            return dict(self.code)

    def shown_code(self):
        c = self.code
        return {"digits": c["digits"], "until": c["until"]} if c and c["until"] > time.time() and c["wrong"] < TRIES else None

    def pair(self, digits, agent, ip):
        """The right code → a new device and its key. A code works once."""
        digits = re.sub(r"\D", "", str(digits or ""))
        with self.lock:
            c = self.code
            if not c or c["until"] <= time.time() or c["wrong"] >= TRIES:
                self.code = None
                raise Refused(403, "No pairing code is open. On the computer, open Sim Pilot, Settings, Other devices, and show a code.")
            if not hmac.compare_digest(digits.encode(), c["digits"].encode()):
                c["wrong"] += 1
                left = TRIES - c["wrong"]
                if not left:
                    self.code = None
                    raise Refused(403, "Wrong code, and that was the last try for it. Show a new code on the computer.")
                raise Refused(403, f"Wrong code. {left} more tr{'y' if left == 1 else 'ies'} for this one.")
            self.code = None
            key = secrets.token_urlsafe(32)
            device = {"id": secrets.token_hex(6), "hash": _hash(key), "name": device_name(agent), "ip": ip, "at": time.time(), "seen": time.time()}
            self.state["devices"].append(device)
            self.save()
            return key, device

    # Devices ------------------------------------------------------------------------------------------------
    def device(self, key):
        """The device with this key, or None."""
        if not key:
            return None
        wanted = _hash(key)
        for d in self.state["devices"]:
            if hmac.compare_digest(d["hash"], wanted):
                if time.time() - self._seen.get(d["id"], 0) > 60:  # remembered now and then, not at each request
                    self._seen[d["id"]] = time.time()
                    with self.lock:
                        d["seen"] = time.time()
                        self.save()
                return d
        return None

    def remove(self, which):
        with self.lock:
            self.state["devices"] = [] if which == "all" else [d for d in self.state["devices"] if d["id"] != which]
            self.save()

    def view(self, port, running, error=None):
        listed = [{k: d.get(k) for k in ("id", "name", "ip", "at", "seen")} for d in self.state["devices"]]
        return {"on": self.state["on"], "running": running, "port": port, "error": error,
                "addresses": [f"http://{h}/" for h in sorted(self.hosts(port))] if running else [],
                "code": self.shown_code() if running else None, "devices": listed}
