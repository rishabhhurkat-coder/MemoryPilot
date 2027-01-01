"""Reads Windows memory and Claude's chats. Standard library only, no window code here."""
import ctypes as C
import json
import time
from collections import namedtuple
from ctypes import wintypes as W
from pathlib import Path

from parts import OTHER, WIN, describe

ntdll, psapi, user32 = C.WinDLL("ntdll"), C.WinDLL("psapi"), C.WinDLL("user32")
kernel = C.WinDLL("kernel32", use_last_error=True)
kernel.OpenProcess.restype = W.HANDLE
kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
kernel.TerminateProcess.argtypes = [W.HANDLE, W.UINT]
kernel.CloseHandle.argtypes = [W.HANDLE]
kernel.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(C.c_uint64)] * 4
kernel.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
WINDOW_CALLBACK = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
user32.EnumWindows.argtypes = [WINDOW_CALLBACK, W.LPARAM]
user32.GetForegroundWindow.restype = W.HWND
user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]

MB, GB = 1024 ** 2, 1024 ** 3
SESSIONS = Path.home() / ".claude" / "sessions"
Process = namedtuple("Process", "pid parent name created private")
Chat = namedtuple("Chat", "pid name status idle_minutes bytes working")

# What a chat that does nothing has under it. Anything else (bash, pwsh, python) is a running command.
HELPERS = {"claude.exe", "conhost.exe", "cmd.exe", "node.exe", "docker.exe", "docker-mcp.exe"}

NAMES = {
    "claude.exe": "Claude app", "chatgpt.exe": "ChatGPT", "chrome.exe": "Chrome", "msedge.exe": "Edge",
    "copilotapp.exe": "Copilot", "copilotapphost.exe": "Copilot", "odin95_64.exe": "ODIN",
    "tally.exe": "Tally", "tallyprime.exe": "Tally", "tallygatewayserver.exe": "Tally", "tallyscheduler.exe": "Tally",
    "tallyconnector.exe": "Tally Connector", "whatsapp.root.exe": "WhatsApp", "whatsapp.exe": "WhatsApp",
    "onedrive.exe": "OneDrive", "googledrivefs.exe": "Google Drive", "code.exe": "VS Code", "excel.exe": "Excel",
    "winword.exe": "Word", "acrobat.exe": "Acrobat", "adobecollabsync.exe": "Acrobat", "ms-teams.exe": "Teams",
    "tradingview.exe": "TradingView", "systemsettings.exe": "Windows Settings", "filecoauth.exe": "OneDrive",
    "codex-computer-use-swift.exe": "ChatGPT", "vmmemwsl.exe": "Docker / Linux", "vmmem.exe": "Docker / Linux",
}
# These run for the program that started them, so they count and close with it.
PARTS = {"node.exe", "msedgewebview2.exe", "codex.exe"}
# Only these can be closed, each with what the user must know first. ODIN, Tally, McAfee and Windows are not here, on purpose.
SAVE, SYNC = "Save your work in it first.", "Your files stop syncing until you open it again."
MAY_CLOSE = {
    "Chrome": SAVE, "Edge": SAVE + " This screen stays open, so less may be freed.", "VS Code": SAVE, "Acrobat": SAVE,
    "Excel": SAVE, "Word": SAVE, "ChatGPT": "An answer or task that is running in it stops.",
    "Copilot": "An answer that is running in it stops.",
    "WhatsApp": "No messages or calls arrive on this PC until you open it again.",
    "OneDrive": SYNC, "Google Drive": SYNC,
    "Windows Settings": "Nothing is lost.", "Teams": "No messages or calls arrive on this PC until you open it again.",
    "TradingView": SAVE,
    "Document Reader": "Bills that are being read now are read again at the next start.",
}
SUGGEST = {"Chrome", "Edge", "VS Code", "Acrobat", "ChatGPT", "Copilot", "WhatsApp", "Teams", "TradingView", "Windows Settings"}
# Only their windows are closed, never the program behind them: an unsaved file or this screen could be lost.
WINDOWS_ONLY = {"Edge", "Excel", "Word"}
NOTHING_TO_SAVE = {"Windows Settings"}  # ended at once: it has nothing that could ask
TITLE = "MemoryPilot"  # of our own window, which is never closed as a part of the browser
KINDS = {  # the colours of the ring: a program always keeps its colour
    "Claude": ["Claude chats", "Claude app"],
    "Browsers and WhatsApp": ["Chrome", "Edge", "WhatsApp", "Teams"],
    "Your work": ["ODIN", "Tally", "Tally Connector", "Document Reader", "Excel", "Word", "Acrobat", "TradingView"],
    "ChatGPT and Copilot": ["ChatGPT", "Copilot"],
    "McAfee and Dell": ["McAfee", "Dell programs"],
}


def kind(name):
    return next((k for k, names in KINDS.items() if name in names), "Windows and other programs")


class PerformanceInfo(C.Structure):
    _fields_ = [("cb", W.DWORD)] + [(n, C.c_size_t) for n in (
        "commit", "limit", "peak", "ram", "free", "cache", "kernel", "paged", "nonpaged", "page")] + [
        (n, W.DWORD) for n in ("handles", "processes", "threads")]


def totals():
    """(free RAM, all RAM, reserved, most that can be reserved) in bytes."""
    p = PerformanceInfo(cb=C.sizeof(PerformanceInfo))
    if not psapi.GetPerformanceInfo(C.byref(p), p.cb):
        raise OSError("Windows did not give the memory numbers")
    return tuple(n * p.page for n in (p.free, p.ram, p.commit, p.limit))


def processes():
    """Every process, also the protected ones of McAfee, in one cheap call (64-bit Windows)."""
    size = 1 << 20
    while True:
        buffer, needed = C.create_string_buffer(size), W.ULONG()
        status = ntdll.NtQuerySystemInformation(5, buffer, size, C.byref(needed)) & 0xFFFFFFFF
        if status != 0xC0000004:  # buffer too small
            break
        size = max(size * 2, needed.value + 65536)
    if status:
        raise OSError(f"Windows did not give the program list ({status:#x})")
    found, at, base = {}, 0, C.addressof(buffer)
    number = lambda offset: C.c_uint64.from_address(base + at + offset).value
    while True:
        length, text = C.c_uint16.from_address(base + at + 56).value, number(64)
        name = C.wstring_at(text, length // 2) if text else "Idle"
        pid = number(80)
        found[pid] = Process(pid, number(88), name.lower(), number(32), number(200))
        step = C.c_uint32.from_address(base + at).value
        if not step:
            return found
        at += step


def tree(pid, procs):
    """The process and all it started. A parent that is younger than its child is a reused number."""
    children = {}
    for p in procs.values():
        if p.parent in procs and p.pid != p.parent and procs[p.parent].created <= p.created:
            children.setdefault(p.parent, []).append(p.pid)
    out, todo = [], [pid]
    while todo:
        one = todo.pop(0)
        out.append(one)
        todo += children.get(one, [])
    return out


def chats(procs, folder=SESSIONS, now=None):
    """Claude's open chats. A file that is old, damaged or of another process is left out."""
    now, out = now or time.time(), []
    for file in folder.glob("*.json"):
        try:
            d = json.loads(file.read_text(encoding="utf-8"))
            p = procs.get(d["pid"])
            if not p or p.name != "claude.exe" or abs(p.created - int(d["procStart"])) > 10_000_000:
                continue
            members = tree(p.pid, procs)
            out.append(Chat(p.pid, d.get("name") or "Chat without a name", d["status"],
                            (now - d["statusUpdatedAt"] / 1000) / 60, sum(procs[m].private for m in members),
                            any(procs[m].name not in HELPERS for m in members)))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(out, key=lambda c: -c.idle_minutes)


def may_close(chat, minutes):
    return chat.status == "idle" and not chat.working and chat.idle_minutes >= minutes


def _path(pid):
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    text, size = C.create_unicode_buffer(1024), W.DWORD(1024)
    ok = kernel.QueryFullProcessImageNameW(handle, 0, text, C.byref(size))
    kernel.CloseHandle(handle)
    return text.value.lower() if ok else ""


_paths = {}


def known_path(p):
    """A process keeps its path, so it is asked once."""
    key = (p.pid, p.created)
    if key not in _paths:
        if len(_paths) > 5000:
            _paths.clear()
        _paths[key] = _path(p.pid)
    return _paths[key]


def origin(p, procs):
    """The program a helper works for, or the process itself."""
    while p.name in PARTS and p.parent in procs and p.parent != p.pid and procs[p.parent].created <= p.created:
        p = procs[p.parent]
    return p


def split(pids, procs):
    """What is inside a group: [name, what it is, bytes, how many], biggest first."""
    out = {}
    for pid in pids:
        p = procs[pid]
        top = p if p.name == "node.exe" else origin(p, procs)
        label, what, _ = describe(top.name)
        one = out.setdefault(label, [label, what, 0, 0])
        one[2] += p.private
        one[3] += 1
    return sorted(out.values(), key=lambda o: -o[2])


def groups(procs, open_chats, own_pid, path=None):
    """{plain name: (bytes, pids)}, biggest first."""
    owner = {}
    for p in procs.values():
        if p.name in ("python.exe", "pythonw.exe") and "\\invoice-reader\\" in (path(p.pid) if path else known_path(p)):
            owner.update(dict.fromkeys(tree(p.pid, procs), "Document Reader"))
    for c in open_chats:
        owner.update(dict.fromkeys(tree(c.pid, procs), "Claude chats"))
    owner[own_pid] = "MemoryPilot (this app)"
    out = {}
    for p in procs.values():
        top = origin(p, procs)
        name = owner.get(p.pid) or NAMES.get(top.name)
        if not name:
            name = "McAfee" if p.name.startswith(("mc-", "mcafee", "mfe", "uihost", "servicehost")) else \
                "Dell programs" if p.name.startswith(("dell", "supportassist", "serviceshell")) else \
                describe(top.name, path(top.pid) if path else known_path(top))[2]
        size, pids = out.get(name, (0, []))
        out[name] = (size + p.private, pids + [p.pid])
    return dict(sorted(out.items(), key=lambda g: -g[1][0]))


def close_chat(pid, minutes):
    """Closes one idle chat with its helpers. Looks again first: it may have started to work. Gives the bytes, or 0."""
    procs = processes()
    chat = next((c for c in chats(procs) if c.pid == pid), None)
    if not chat or not may_close(chat, minutes):
        return 0
    end(tree(pid, procs), procs)  # the chat itself first, then its helpers
    time.sleep(0.5)
    return 0 if pid in processes() else chat.bytes


def end(pids, procs):
    for one in pids:
        handle = kernel.OpenProcess(0x1001, False, one)
        if not handle:
            continue
        times = [C.c_uint64() for _ in range(4)]
        kernel.GetProcessTimes(handle, *map(C.byref, times))
        if times[0].value == procs[one].created:  # still the same process
            kernel.TerminateProcess(handle, 0)
        kernel.CloseHandle(handle)


class LastInput(C.Structure):
    _fields_ = [("size", W.UINT), ("time", W.DWORD)]


def in_front():
    """The process of the window you work in, or 0 when nobody touched the PC for 5 minutes."""
    last = LastInput(size=C.sizeof(LastInput))
    user32.GetLastInputInfo(C.byref(last))
    if (kernel.GetTickCount() - last.time) & 0xFFFFFFFF > 300_000:
        return 0
    window, owner, text = user32.GetForegroundWindow(), W.DWORD(), C.create_unicode_buffer(300)
    user32.GetWindowTextW(W.HWND(window), text, 300)
    user32.GetWindowThreadProcessId(W.HWND(window), C.byref(owner))
    return 0 if text.value.startswith(TITLE) else owner.value  # looking at this screen is not using Edge


def windows(pids):
    found, pids = [], set(pids)

    def look(window, _):
        owner = W.DWORD()
        user32.GetWindowThreadProcessId(W.HWND(window), C.byref(owner))
        if owner.value in pids and user32.IsWindowVisible(W.HWND(window)) and user32.GetWindowTextLengthW(W.HWND(window)):
            text = C.create_unicode_buffer(300)
            user32.GetWindowTextW(W.HWND(window), text, 300)
            if not text.value.startswith(TITLE):
                found.append(window)
        return True
    user32.EnumWindows(WINDOW_CALLBACK(look), 0)
    return found


def close_program(name, members, wait=4):
    """Closes like the X does. Ends what stays in the background, but never a program that still shows a window:
    it may be asking to save. members() gives the numbers of its processes now. True when it is closed."""
    if name in NOTHING_TO_SAVE:
        end(members(), processes())
    for window in windows(members()):
        user32.PostMessageW(window, 0x10, 0, 0)
    until = time.time() + wait
    while time.time() < until and (windows(members()) if name in WINDOWS_ONLY else members()):
        time.sleep(0.25)
    if windows(members()):
        return False
    if name not in WINDOWS_ONLY:
        end(members(), processes())
        time.sleep(0.5)
        return not members()
    return True
