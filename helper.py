"""The watcher (light, always on) and the small local server behind the screen."""
import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import memory as m
import parts

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))  # inside the installed program, or this folder
DATA = Path(os.environ["LOCALAPPDATA"], "MemoryPilot")
SETTINGS, USAGE, LOG, WEB = DATA / "settings.json", DATA / "usage.json", DATA / "log", HERE / "web"
PORT = 8021
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/icon.svg": ("icon.svg", "image/svg+xml"),
         "/hanken.woff2": ("hanken.woff2", "font/woff2")}
NEVER = {"ODIN", "Tally", "Tally Connector", "McAfee"}  # shown with a lock that does not open
KEEP = {"ODIN": "Your work", "Tally": "Your work", "Tally Connector": "Your work", "McAfee": "Virus protection",
        "Claude chats": "Close them one by one in the list of chats", "Claude app": "Closing it would stop every chat",
        "Dell programs": "Part of this PC, started by Windows"}


def write(kind, line):
    """One file a day, 30 days. A full or locked disk must not stop the app."""
    try:
        LOG.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        with open(LOG / f"{now:%Y-%m-%d}.txt", "a", encoding="utf-8") as f:
            f.write(f"{now:%H:%M:%S}  {kind:<7}{line}\n")
        for old in LOG.glob("????-??-??.txt"):
            if old.stem < f"{now - timedelta(days=30):%Y-%m-%d}":
                old.unlink()
    except OSError:
        pass


def gb(size):
    return f"{size / m.GB:.1f} GB" if size >= m.GB else f"{size / m.MB:.0f} MB"


def size_of(text):
    number, unit = text.split()
    return float(number) * (m.GB if unit == "GB" else m.MB)


def day(date):
    """The log of one day for the screen: every minute, and what happened."""
    days = sorted((f.stem for f in LOG.glob("????-??-??.txt")), reverse=True)
    date = date if date in days else days[0] if days else ""
    minutes, events = [], []
    if date:
        for line in (LOG / f"{date}.txt").read_text(encoding="utf-8", errors="replace").splitlines():
            at, kind, text = line[:8], line[10:17].strip(), line[17:].strip()
            found = re.match(r"free ([\d.]+ [GM]B), reserved (.+?) \| (.*)", text) if kind == "MEMORY" else None
            if found:
                programs = re.findall(r"(.+?) ([\d.]+ [GM]B)(?:, |$)", found[3])
                minutes.append([at, size_of(found[1]), found[2], [[n, size_of(s), m.kind(n)] for n, s in programs]])
            elif kind != "MEMORY":
                events.append([at, kind, text])
    return {"days": days, "day": date, "minutes": minutes, "events": events[::-1]}


# Not in the report: they belong to the PC or to your work all day.
ALWAYS = {parts.WIN, parts.OTHER, "Claude chats", "Claude app", "MemoryPilot (this app)", "ODIN", "Tally", "Tally Connector",
          "McAfee", "Dell programs"}


class Watcher:
    def __init__(self, alarm=lambda text: None):
        self.alarm, self.freed, self.last_log, self.last_alarm = alarm, 0, 0, 0
        self.past, self.stop, self.lock = deque(maxlen=60), threading.Event(), threading.Lock()
        try:
            saved = json.loads(SETTINGS.read_text())
        except (OSError, ValueError):
            saved = {}
        try:
            self.usage = json.loads(USAGE.read_text())
        except (OSError, ValueError):
            self.usage = {}
        self.last_look, self.paused = time.time(), False  # a pause ends with the next start
        self.locked = {n for n in saved.get("locked", []) if n in m.MAY_CLOSE}
        self.auto, self.minutes = bool(saved.get("auto", True)), int(saved.get("minutes", 15))

    def save(self, auto, minutes):
        self.auto, self.minutes = bool(auto), min(240, max(5, int(minutes)))
        self.store()

    def store(self):
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps({"auto": self.auto, "minutes": self.minutes, "locked": sorted(self.locked)}))

    def lock_program(self, name, on):
        """Never close: the program then has no Close button anywhere."""
        if name not in m.MAY_CLOSE:
            raise ValueError("This program is not closed from here")
        (self.locked.add if on else self.locked.discard)(name)
        self.store()

    def pause(self, on):
        if on != self.paused:
            self.paused, self.last_look = on, time.time()
            write("PAUSE" if on else "PLAY", "Watching is paused" if on else "Watching again")

    def shut_down(self):
        """A full shutdown that waits for nobody: open programs are ended without asking to save."""
        self.keep_usage()
        write("OFF", "The PC was shut down from here")
        done = subprocess.run(["shutdown", "/s", "/f", "/t", "0"], capture_output=True, text=True, creationflags=0x08000000)
        if done.returncode:
            raise OSError(done.stderr.strip() or "Windows did not shut down")

    def run(self):
        write("START", "MemoryPilot opened")
        while not self.stop.is_set():
            try:
                if not self.paused:
                    self.look()
            except Exception as problem:  # one bad reading must not end the watching
                write("ERROR", repr(problem))
            self.stop.wait(10)

    def look(self):
        free, _, used, limit = m.totals()
        procs = m.processes()
        chats = m.chats(procs)
        groups = m.groups(procs, chats, os.getpid())
        self.count(procs, groups)
        if time.time() - self.last_log >= 60:
            self.last_log = time.time()
            self.past.append(free)
            self.keep_usage()
            write("MEMORY", f"free {gb(free)}, reserved {gb(used)} of {gb(limit)} | "
                  + ", ".join(f"{n} {gb(s)}" for n, (s, _) in list(groups.items())[:8]))
        for c in chats if self.auto else []:
            if m.may_close(c, self.minutes):
                self.close_chat(c.pid, self.minutes)
        if (free < m.GB or used / limit > .9) and time.time() - self.last_alarm > 1800:
            self.last_alarm = time.time()
            write("ALARM", f"free {gb(free)}, reserved {used / limit:.0%}")
            self.alarm(gb(free))

    def programs(self, procs, groups):
        """{name: (bytes, pids)} of what the report is about: the apps, and each small program by itself."""
        out = {n: g for n, g in groups.items() if n not in ALWAYS}
        for pid in groups.get(parts.OTHER, (0, []))[1]:
            name = parts.describe(m.origin(procs[pid], procs).name)[0]
            size, pids = out.get(name, (0, []))
            out[name] = (size + procs[pid].private, pids + [pid])
        return out

    def count(self, procs, groups):
        """Adds the seconds since the last look: running, with a window, and worked in."""
        now = time.time()
        passed, self.last_look = min(30, max(0, now - self.last_look)), now  # asleep is not running
        today, front = self.usage.setdefault(f"{datetime.now():%Y-%m-%d}", {}), m.in_front()
        for name, (size, pids) in self.programs(procs, groups).items():
            one = today.setdefault(name, [0, 0, 0, 0])  # running, window, used, biggest
            one[0] += passed
            one[1] += passed if m.windows(pids) else 0
            one[2] += passed if front in pids else 0
            one[3] = max(one[3], size)

    def keep_usage(self):
        for old in sorted(self.usage)[:-14]:
            del self.usage[old]
        try:
            new = USAGE.with_suffix(".new")
            new.write_text(json.dumps(self.usage))
            new.replace(USAGE)  # never half a file, also when the PC hangs just now
        except OSError:
            pass

    def report(self):
        """The last 7 days: what sits in the background and is not used."""
        procs = m.processes()
        now = self.programs(procs, m.groups(procs, m.chats(procs), os.getpid()))
        starts, rows, tiny = parts.startup(m.NAMES), [], 0
        days = sorted(self.usage)[-7:]
        for name in {n for d in days for n in list(self.usage[d])} | set(now):
            seen = [self.usage[d][name] for d in days if name in self.usage[d]]
            running, window, used = (sum(s[i] for s in seen) for i in range(3))
            size, pids = now.get(name, (0, []))
            what = parts.ABOUT.get(name) or next((w for n, w, _ in parts.KNOWN.values() if n == name), "")
            if running < 1800:
                advice = "wait"
            elif used >= 60:
                advice = "used"
            elif name in m.SUGGEST:
                advice = "unused"
            else:
                advice = "helper"
            on = starts[name]["on"] if name in starts else None
            if on is None and any(procs[p].parent in procs and procs[procs[p].parent].name == "services.exe" for p in pids):
                on = "service"
            if advice != "unused" and size < 20 * m.MB and name not in m.MAY_CLOSE:
                tiny += 1
                continue
            rows.append({"name": name, "size": size, "most": max([s[3] for s in seen] + [size]), "running": running, "window": window,
                         "used": used, "days": len(seen), "what": what, "advice": advice, "starts": on,
                         "since": min(procs[p].created for p in pids) / 1e7 - 11644473600 if pids else None,
                         "can_lock": name in m.MAY_CLOSE, "locked": name in self.locked,
                         "close": bool(pids) and name in m.MAY_CLOSE and name not in self.locked and (name not in m.WINDOWS_ONLY or bool(m.windows(pids))),
                         "warn": m.MAY_CLOSE.get(name, "")})
        order = ["unused", "helper", "wait", "used"]
        return {"rows": sorted(rows, key=lambda r: (order.index(r["advice"]), -r["size"])), "days": days, "tiny": tiny,
                "starts": [{"name": n, "on": s["on"], "can": s["can"]} for n, s in starts.items()]}

    def close_chat(self, pid, minutes=0):
        with self.lock:
            chat = next((c for c in m.chats(m.processes()) if c.pid == pid), None)
            size = m.close_chat(pid, minutes) if chat else 0
            self.freed += size
        if chat:
            write("CLOSED" if size else "KEPT", f"Claude chat '{chat.name}', idle {chat.idle_minutes:.0f} min, {gb(chat.bytes)}")
        return size

    def close_program(self, name):
        if name not in m.MAY_CLOSE or name in self.locked:
            raise ValueError(f"{name} is never closed from here")
        group = lambda: m.groups(m.processes(), [], os.getpid()).get(name, (0, []))
        size, pids = group()
        if name == "Document Reader":  # its own stop, the same as the icon on the desktop
            line = http.client.HTTPConnection("127.0.0.1", 8020, timeout=5)
            line.request("POST", "/api/stop")
            if line.getresponse().status != 200:
                raise OSError("Document Reader could not be stopped from here")
            for _ in range(40):
                if not group()[1]:
                    break
                time.sleep(0.25)
            closed = not group()[1]
        else:
            if name == "OneDrive" and pids:  # Microsoft's own way to end it
                subprocess.Popen([m._path(pids[0]), "/shutdown"])
            closed = m.close_program(name, lambda: group()[1])
        freed = max(0, size - group()[0])
        with self.lock:
            self.freed += freed
        write("CLOSED" if closed else "KEPT", f"{name}, asked by the user, {gb(freed)} freed")
        return {"closed": closed, "freed": freed, "asking": bool(m.windows(group()[1]))}

    def state(self):
        free, ram, used, limit = m.totals()
        procs = m.processes()
        chats = m.chats(procs)
        programs, tips = [], []
        for name, (size, pids) in m.groups(procs, chats, os.getpid()).items():
            note, close = KEEP.get(name, ""), False
            if name in m.MAY_CLOSE:
                open_windows = bool(m.windows(pids))
                note = "" if open_windows or name == "Document Reader" else "No window, runs in the background"
                close = name not in self.locked and (open_windows or name not in m.WINDOWS_ONLY)
                if close and name in m.SUGGEST and size >= 300 * m.MB:
                    tips.append({"program": name, "name": name, "why": note or "Save your work in it first", "size": size})
            programs.append({"name": name, "size": size, "kind": m.kind(name), "note": note, "close": close, "locked": name in self.locked or name in NEVER, "parts": m.split(pids, procs),
                             "warn": m.MAY_CLOSE.get(name, "")})
        for c in chats:
            if m.may_close(c, 5):
                tips.append({"chat": c.pid, "name": c.name, "why": f"Claude chat, idle for {c.idle_minutes:.0f} min", "size": c.bytes})
        return {
            "free": free, "ram": ram, "used": used, "limit": limit, "freed": self.freed, "past": [*self.past, free],
            "level": "bad" if free < m.GB or used / limit > .9 else "low" if free < 2 * m.GB else "good",
            "programs": programs, "tips": sorted(tips, key=lambda t: -t["size"])[:5],
            "chats": [{"id": c.pid, "name": c.name, "size": c.bytes, "busy": c.status != "idle" or c.working, "close": m.may_close(c, 0), "state":
                       "Working" if c.status != "idle" else "A command is still running" if c.working
                       else f"Idle for {c.idle_minutes:.0f} min"} for c in chats],
            "auto": self.auto, "minutes": self.minutes, "paused": self.paused, "page": (WEB / "index.html").stat().st_mtime, "claude": m.SESSIONS.exists()}


def server(watcher, port=PORT):
    token = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):  # pythonw has no console to write to
            pass

        def reply(self, code, body=b"", kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def ours(self):
            """Only this page: a website in the browser cannot fake the Host, nor know the token."""
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.ours():
                return self.reply(403)
            if self.path == "/state":
                try:
                    return self.reply(200, json.dumps(watcher.state()).encode())
                except OSError as problem:
                    return self.reply(500, json.dumps({"problem": str(problem)}).encode())
            if self.path == "/report":
                return self.reply(200, json.dumps(watcher.report()).encode())
            if self.path.startswith("/day"):  # the date is only compared with the files that exist
                return self.reply(200, json.dumps(day(self.path[5:])).encode())
            if self.path not in FILES:
                return self.reply(404)
            name, kind = FILES[self.path]
            self.reply(200, (WEB / name).read_bytes().replace(b"{{TOKEN}}", token.encode()), kind)

        def do_POST(self):
            if not self.ours() or not secrets.compare_digest(self.headers.get("X-Memory", ""), token):
                return self.reply(403)
            try:
                d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 10_000)) or b"{}")
                answer = {}
                if self.path == "/close" and "chat" in d:
                    answer = {"freed": watcher.close_chat(int(d["chat"]))}
                elif self.path == "/close":
                    answer = watcher.close_program(d["program"])
                elif self.path == "/settings":
                    watcher.save(d["auto"], d["minutes"])
                elif self.path == "/startup":
                    os.startfile("ms-settings:startupapps")  # Windows' own page, the user decides there
                elif self.path == "/pause":
                    watcher.pause(bool(d["on"]))
                elif self.path == "/lock":
                    watcher.lock_program(d["program"], bool(d["on"]))
                elif self.path == "/start":
                    parts.switch(d["program"], bool(d["on"]), m.NAMES)
                    write("SWITCH", f"{d['program']} {'starts' if d['on'] else 'no longer starts'} with Windows")
                elif self.path == "/shutdown":
                    watcher.shut_down()
                else:
                    return self.reply(404)
                self.reply(200, json.dumps(answer).encode())
            except (ValueError, KeyError, TypeError, OSError) as problem:
                self.reply(400, json.dumps({"problem": str(problem)}).encode())

    return ThreadingHTTPServer(("127.0.0.1", port), Handler), token
