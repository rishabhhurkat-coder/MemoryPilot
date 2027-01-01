# MemoryPilot

**See where your PC's memory goes, and get it back.** Designed by [H&L Software](https://hnlsoftware.in).

![MemoryPilot](docs/screen.jpg)

## Download
1. Get `MemoryPilot-Setup.exe` from the [latest release](../../releases/latest).
2. Open it and follow the steps. No administrator and no other software is needed.
3. Windows may say "Windows protected your PC", because the program is not signed yet. Click **More info**, then **Run anyway**.

For Windows 10 and 11, 64-bit.

## What it does
- **Now**: free memory, which programs use it, and a Close button for what can go. Windows itself is split into its parts too.
- **Background apps**: what runs all day without being used. Close several at once, lock what must never be closed, and switch what starts with Windows on or off.
- **Log**: free memory through the day, and what used it in any minute.
- Closes Claude Code chats that sit idle, if you use Claude. A closed chat is not deleted.
- Warns you when memory is nearly full. Pause, dark mode and a shutdown button are at the top right.

## Good to know
- A program that still shows a window, such as "Do you want to save?", is never forced to close.
- **The shutdown button does not wait.** It closes everything at once without asking to save. It asks you once before.
- Everything stays on your PC: there is no account, and nothing is sent anywhere. The log and settings are in `%LOCALAPPDATA%\MemoryPilot` and stay there after uninstalling, so delete that folder if you do not want them.

## Build it yourself
Needs Python 3.13 and [Inno Setup 6](https://jrsoftware.org/isdl.php). Then run `build.ps1`: it runs the checks and makes `dist\MemoryPilot-Setup.exe`.

The font is Hanken Grotesk, under the SIL Open Font License (`web/Hanken-LICENSE.txt`).
