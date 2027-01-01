"""Run: py test_memory.py. Closes nothing."""
import json
import os
import tempfile
from pathlib import Path

import memory as m

P = m.Process
procs = {p.pid: p for p in [
    P(10, 1, "claude.exe", 1000, 300), P(11, 10, "cmd.exe", 1001, 5), P(12, 11, "node.exe", 1002, 60),
    P(20, 1, "claude.exe", 2000, 300), P(21, 20, "bash.exe", 2001, 5),
    P(30, 1, "claude.exe", 3000, 300), P(40, 10, "tally.exe", 5, 500), P(50, 1, "claude.exe", 90_000_000, 300)]}
assert m.tree(10, procs) == [10, 11, 12], "Tally is older than its 'parent', so it is not its child"

with tempfile.TemporaryDirectory() as folder:
    for pid, start, status in [(10, 1000, "idle"), (20, 2000, "idle"), (30, 3000, "busy"), (50, 5, "idle"), (99, 1, "idle")]:
        Path(folder, f"{pid}.json").write_text(json.dumps(
            {"pid": pid, "procStart": str(start), "status": status, "statusUpdatedAt": 0, "name": str(pid)}))
    Path(folder, "bad.json").write_text("{")
    found = {c.pid: c for c in m.chats(procs, Path(folder), now=20 * 60)}
assert set(found) == {10, 20, 30}, "a reused number, a dead chat and a damaged file are left out"
assert m.may_close(found[10], 15) and not m.may_close(found[10], 21)
assert not m.may_close(found[20], 15), "a running command keeps the chat open"
assert not m.may_close(found[30], 15), "a busy chat stays open"
assert found[10].bytes == 365

g = m.groups(procs, [found[10]], 0, path=lambda pid: "")
assert g["Claude chats"] == (365, [10, 11, 12]) and g["Tally"][0] == 500
assert not {"ODIN", "Tally", "Tally Connector", "McAfee"} & set(m.MAY_CLOSE)

real = m.processes()
assert real[os.getpid()].name.startswith("py") and real[os.getpid()].private > m.MB
free, ram, used, limit = m.totals()
assert 0 < free < ram and 0 < used < limit
print("all good")

parts = {p.pid: p for p in [P(1, 0, "chatgpt.exe", 1, 9), P(2, 1, "node.exe", 2, 5), P(3, 2, "node.exe", 3, 5), P(4, 7, "node.exe", 4, 1)]}
assert m.groups(parts, [], 0)["ChatGPT"] == (19, [1, 2, 3]), "its hidden helpers count and close with it, others do not"
assert m.WINDOWS_ONLY | m.SUGGEST <= set(m.MAY_CLOSE) and "Claude app" not in m.MAY_CLOSE

import parts as words
assert words.describe("svchost.exe")[2] == words.WIN and words.describe("new.exe", "c:\\windows\\new.exe")[2] == words.WIN
assert words.describe("new.exe", "c:\\apps\\new.exe") == ("new", "", words.OTHER)
live = m.processes()
for name, (size, pids) in m.groups(live, [], 0).items():
    assert sum(s[2] for s in m.split(pids, live)) == size, "the split adds up to the group"

# Real closing, on three small programs of our own, started here.
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

shows = "import tkinter as t; w=t.Tk(); w.title('closing test'); w.protocol('WM_DELETE_WINDOW', {}); w.mainloop(); import time; time.sleep(60)"
kinds = {"hidden": "import time; time.sleep(60)", "goes to the background": shows.format("w.destroy"), "asks to save": shows.format("lambda: 0")}
started = {k: subprocess.Popen([sys._base_executable, "-c", code], creationflags=0x08000000) for k, code in kinds.items()}
alive = lambda p: [p.pid] if p.poll() is None else []
try:
    until = time.time() + 10
    while time.time() < until and not all(m.windows([started[k].pid]) for k in list(kinds)[1:]):
        time.sleep(.1)
    with ThreadPoolExecutor() as pool:
        closed = dict(zip(kinds, pool.map(lambda p: m.close_program("ChatGPT", lambda: alive(p), wait=2), started.values())))
    assert closed == {"hidden": True, "goes to the background": True, "asks to save": False}, closed
    assert started["asks to save"].poll() is None, "a program that still shows a window is never ended"
finally:
    for p in started.values():
        p.kill()

# The screen's server: only our own page may ask for anything to be closed.
import threading
import urllib.error
import urllib.request

import helper

helper.write = lambda *_: None
assert set(sum(m.KINDS.values(), [])) <= set(m.NAMES.values()) | {"Claude chats", "Document Reader", "McAfee", "Dell programs"}
helper.USAGE = Path(tempfile.mkdtemp()) / "usage.json"
helper.SETTINGS = helper.USAGE.parent / "settings.json"
watcher = helper.Watcher()
watcher.last_look -= 20
watcher.look()
today = list(watcher.usage.values())[-1]
assert all(19 < one[0] < 31 and one[1] <= one[0] and one[2] <= one[0] for one in today.values()), today
assert helper.USAGE.exists() and not set(today) & helper.ALWAYS
for name, seconds in {"ChatGPT": [7200, 0, 0, 9], "Chrome": [7200, 7200, 900, 9], "OneDrive": [7200, 0, 0, 9], "Word": [60, 0, 0, 9]}.items():
    today[name] = seconds
advice = {r["name"]: r["advice"] for r in watcher.report()["rows"]}
assert [advice[n] for n in ("ChatGPT", "Chrome", "OneDrive", "Word")] == ["unused", "used", "helper", "wait"], advice
helper.LOG = helper.USAGE.parent
(helper.LOG / "2027-01-01.txt").write_text("10:00:00  MEMORY free 512 MB, reserved 1.0 GB of 2.0 GB | Chrome 1.0 GB, Windows and small programs 3 MB\n10:00:01  CLOSED X\nbroken\n")
one = helper.day("../../secret")
assert one["day"] == "2027-01-01" and one["minutes"] == [["10:00:00", 512 * m.MB, "1.0 GB of 2.0 GB", [["Chrome", m.GB, "Browsers and WhatsApp"], ["Windows and small programs", 3 * m.MB, "Windows and other programs"]]]]
assert ["10:00:01", "CLOSED", "X"] in one["events"]
web, token = helper.server(watcher, port=0)
threading.Thread(target=web.serve_forever, daemon=True).start()


def ask(path, body=None, **headers):
    url = f"http://127.0.0.1:{web.server_port}{path}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, headers)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


assert token.encode() in ask("/")[1]
state = json.loads(ask("/state")[1])
assert abs(sum(p["size"] for p in state["programs"]) - sum(p.private for p in m.processes().values())) < 2 * m.GB
assert ask("/state", Host="evil.example")[0] == 403
assert ask("/../memory.py")[0] == 404
assert ask("/close", b'{"program": "Edge"}')[0] == 403, "no token"
assert ask("/close", b'{"program": "Tally"}', **{"X-Memory": token})[0] == 400, "Tally is never closed"
assert ask("/close", b'{"chat": 4}', **{"X-Memory": token}) == (200, b'{"freed": 0}'), "not a chat"
assert ask("/settings", b"[]", **{"X-Memory": token})[0] == 400
assert ask("/lock", b'{"program": "Chrome", "on": true}', **{"X-Memory": token})[0] == 200
assert ask("/close", b'{"program": "Chrome"}', **{"X-Memory": token})[0] == 400, "a locked program is never closed"
assert helper.Watcher().locked == {"Chrome"}, "the lock is remembered"
assert ask("/lock", b'{"program": "Tally", "on": false}', **{"X-Memory": token})[0] == 400, "the lock of Tally does not open"
assert ask("/pause", b'{"on": true}', **{"X-Memory": token})[0] == 200 and watcher.paused
asked = []
helper.subprocess = type("Fake", (), {"run": staticmethod(lambda a, **k: asked.append(a) or type("R", (), {"returncode": 0}))})
assert ask("/shutdown", b"{}")[0] == 403 and not asked, "no website can shut the PC down"
assert ask("/shutdown", b"{}", **{"X-Memory": token})[0] == 200 and asked == [["shutdown", "/s", "/f", "/t", "0"]]
print("screen: all good")

# The switches, on made-up entries in a key of our own.
import winreg

test = r"Software\MemoryPilotTest"
words.RUN, words.APPROVED, words.STORE_APPS, words.FOLDERS = test + r"\Run", test + r"\Approved", test + r"\Store", ()


def wipe(path):
    for child in words._keys(words.USER, path):
        wipe(path + "\\" + child)
    winreg.DeleteKey(words.USER, path)


try:
    with winreg.CreateKey(words.USER, words.RUN) as key:
        winreg.SetValueEx(key, "odd.id.123", 0, winreg.REG_SZ, r'"C:\x\Some App.exe" -q')
    with winreg.CreateKey(words.USER, words.STORE_APPS + r"\Claude_x\Start") as key:
        winreg.SetValueEx(key, "State", 0, winreg.REG_DWORD, 0)
    look = lambda: {n: s["on"] for n, s in words.startup(m.NAMES).items()}
    assert look() == {"Some App": True, "Claude app": False}, look()
    words.switch("Some App", False, m.NAMES)
    words.switch("Claude app", True, m.NAMES)
    assert look() == {"Some App": False, "Claude app": True}
    assert len(words._values(words.USER, words.APPROVED + r"\Run")["odd.id.123"]) == 12
    words.switch("Some App", True, m.NAMES)
    assert look()["Some App"]
finally:
    wipe(test)
print("switches: all good")
