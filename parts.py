"""Plain words for the programs inside a group, and the switches of what starts with Windows."""
import struct
import time
import winreg
from pathlib import Path

WIN, OTHER = "Windows itself", "Other programs"
# program: (shown as, what it is, group)
_KNOWN = {
    "svchost": ("Windows services", "Network, printing, updates and more", WIN),
    "explorer": ("Desktop, taskbar and folders", "", WIN),
    "dwm": ("Drawing of the screen", "", WIN),
    "startmenuexperiencehost": ("Start menu", "", WIN),
    "searchhost searchindexer searchfilterhost searchprotocolhost": ("Windows Search", "Finds files and programs", WIN),
    "widgetboard widgets widgetservice microsoftstartfeedprovider": (
        "Widgets", "News and weather. Switch off: right-click the taskbar, Taskbar settings, Widgets", WIN),
    "crossdeviceresume crossdeviceservice phoneexperiencehost": ("Phone Link", "Connects your phone with this PC", WIN),
    "securityhealthservice securityhealthsystray mpdefendercoreservice msmpeng nissrv": ("Windows Security", "", WIN),
    "audiodg wavessyssvc64 wavessvc64 rtkauduservice64 intelaudioservice igoaudioservice_x64": ("Sound", "Sound drivers", WIN),
    "intelgraphicssoftware.service intelgraphicssoftware.service.graphics intelgraphicssoftware presentmonservice": (
        "Intel graphics", "Screen driver", WIN),
    "applicationframehost shellexperiencehost shellhost sihost runtimebroker taskhostw backgroundtaskhost dllhost ctfmon "
    "textinputhost appactions useroobebroker smartscreen lockapp": ("Small Windows helpers", "", WIN),
    "system idle registry lsass lsaiso ngciso csrss services smss wininit winlogon fontdrvhost spoolsv wmiprvse wudfhost "
    "conhost dashost wlanext": ("Windows core", "", WIN),
    "memory compression": ("Memory compression", "Windows packs memory here to save room", WIN),
    "secure system": ("Windows core", "", WIN),
    "officeclicktorun": ("Office updates", "", OTHER),
    "ultraviewer_service ultraviewer_desktop": ("UltraViewer", "Remote control of this PC, waits for a connection", OTHER),
    "cowork-svc": ("Claude Cowork service", "", OTHER),
    "cmd powershell pwsh bash windowsterminal openconsole": ("Command windows", "", OTHER),
    "node": ("Helper tools (node)", "n8n and Playwright, one set for each chat", OTHER),
    "python pythonw py": ("Python programs", "", OTHER),
    "claude": ("Claude", "", OTHER),
    "mc-fw-host": ("McAfee main service", "", OTHER),
    "supportassistagent": ("Dell SupportAssist", "", OTHER),
}
KNOWN = {name + ".exe": value for names, value in _KNOWN.items()
         for name in (names.split() if names not in ("memory compression", "secure system") else [names])}
KNOWN.update({n: KNOWN[n + ".exe"] for n in ("system", "idle", "registry", "memory compression", "secure system")})


def describe(name, path=""):
    """(shown as, what it is, group) of one program."""
    return KNOWN.get(name) or (name.removesuffix(".exe"), "", WIN if path.startswith("c:\\windows\\") else OTHER)


ABOUT = {  # what an app is, for the report
    "ChatGPT": "AI chat of OpenAI", "Copilot": "AI chat of Microsoft", "WhatsApp": "Messages and calls", "Teams": "Meetings and chat",
    "Edge": "Browser of Microsoft", "Chrome": "Browser of Google", "OneDrive": "Keeps your files in Microsoft's cloud",
    "Google Drive": "Keeps your files in Google's cloud", "Acrobat": "PDF reader, also syncs shared comments",
    "Document Reader": "Reads your bills and bank statements", "Windows Settings": "The Settings window of Windows",
    "TradingView": "Charts", "VS Code": "Code editor",
}

STORE = {"ChatGPT": "OpenAI.Codex_", "WhatsApp": "5319275A.WhatsAppDesktop_", "Teams": "MSTeams_",
         "Intel graphics": "AppUp.IntelArcSoftware_", "Phone Link": "MicrosoftWindows.CrossDevice_",
         "Microsoft 365 Copilot": "Microsoft.MicrosoftOfficeHub_", "TradingView": "TradingView.Desktop_", "Claude app": "Claude_"}
USER, PC = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
STORE_APPS = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData"
FOLDERS = ((USER, Path.home() / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup"),
           (PC, Path("C:/ProgramData/Microsoft/Windows/Start Menu/Programs/Startup")))


def _values(root, path, flag=0):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | flag) as key:
            return {n: v for n, v, _ in (winreg.EnumValue(key, i) for i in range(winreg.QueryInfoKey(key)[1]))}
    except OSError:
        return {}


def _keys(root, path):
    try:
        with winreg.OpenKey(root, path) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


def startup(names):
    """{program: {"on", "can", "spots"}}: the same switches as Windows' own Startup page. A program can have several.
    can is False when only an administrator may change it."""
    out = {}

    def add(name, root, path, value, on):
        one = out.setdefault(name, {"on": False, "can": True, "spots": []})
        one["on"], one["can"] = one["on"] or on, one["can"] and root == USER
        one["spots"].append((path, value))

    for root, flag, approved in ((USER, 0, "Run"), (PC, winreg.KEY_WOW64_64KEY, "Run"), (PC, winreg.KEY_WOW64_32KEY, "Run32")):
        switch = _values(root, rf"{APPROVED}\{approved}", winreg.KEY_WOW64_64KEY)
        for entry, command in _values(root, RUN, flag).items():
            text = str(command).strip()
            end = text.lower().find(".exe")
            exe = (text[1:].split('"')[0] if text.startswith('"') else text[:end + 4] if end > 0 else entry).split("\\")[-1]
            name = names.get(exe.lower()) or (describe(exe.lower())[0] if exe.lower() in KNOWN else exe.removesuffix(".exe") or entry)
            add(name, root, rf"{APPROVED}\{approved}", entry, not (switch.get(entry) or b"\2")[0] & 1)
    for root, folder in FOLDERS:
        switch = _values(root, rf"{APPROVED}\StartupFolder", winreg.KEY_WOW64_64KEY)
        for link in folder.glob("*.lnk"):
            name = max((n for n in names.values() if n.replace(" ", "").lower() in link.stem.replace(" ", "").lower()),
                       key=len, default=link.stem)
            add(name, root, rf"{APPROVED}\StartupFolder", link.name, not (switch.get(link.name) or b"\2")[0] & 1)
    packages = _keys(USER, STORE_APPS)
    for name, prefix in STORE.items():
        for package in (p for p in packages if p.startswith(prefix)):
            for task in _keys(USER, rf"{STORE_APPS}\{package}"):
                path = rf"{STORE_APPS}\{package}\{task}"
                state = _values(USER, path).get("State")
                if state in (0, 1, 2):  # 3 and 4 are set by a policy of the office
                    add(name, USER, path, "State", state == 2)
    return dict(sorted(out.items(), key=lambda o: o[0].lower()))


def switch(name, on, names):
    """Turns a program's start with Windows on or off, the way Windows' own page does. Nothing is deleted."""
    one = startup(names).get(name)
    if not one:
        raise ValueError(f"{name} is not in the list any more")
    if not one["can"]:
        raise ValueError("Only an administrator can change this one, on Windows' own page")
    for path, value in one["spots"]:
        with winreg.CreateKeyEx(USER, path, 0, winreg.KEY_SET_VALUE) as key:
            if value == "State":
                winreg.SetValueEx(key, value, 0, winreg.REG_DWORD, 2 if on else 1)
            else:
                when = 0 if on else int((time.time() + 11644473600) * 1e7)
                winreg.SetValueEx(key, value, 0, winreg.REG_BINARY, struct.pack("<IQ", 2 if on else 3, when))
