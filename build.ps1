# Makes dist\MemoryPilot-Setup.exe. Needs Python 3.13 and Inno Setup 6 on the PC that builds, nothing on the PC that installs.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { py -3.13 -m venv .venv; .venv\Scripts\python -m pip install -q -r requirements-build.txt }
.venv\Scripts\python test_memory.py
if ($LASTEXITCODE) { throw 'The checks failed, nothing was built' }
.venv\Scripts\python -m PyInstaller --noconfirm --clean --windowed --name MemoryPilot --icon "$PSScriptRoot\web\icon.ico" --add-data "$PSScriptRoot\web;web" --version-file "$PSScriptRoot\version.txt" --specpath build app.pyw --log-level WARN
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
$iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 is missing: https://jrsoftware.org/isdl.php' }
& $iscc /Q setup.iss
if ($LASTEXITCODE) { throw 'Inno Setup failed' }
Get-Item dist\MemoryPilot-Setup.exe | Select-Object Name, Length
