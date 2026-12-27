@echo off
setlocal
cd /d "%~dp0..\.."
echo [1/3] Installing pinned build dependencies (local test build, not an official release)...
python -m pip install --require-hashes --no-deps -r packaging\windows\requirements-build.txt
echo [2/3] Building nexus-sonda.exe (UAC Admin enabled)...
python -m PyInstaller --clean --noconfirm packaging\windows\nexus-sonda.spec
if errorlevel 1 (
    echo [ERROR] Build failed!
    pause
    exit /b 1
)
powershell -NoProfile -Command "(Get-FileHash dist\nexus-sonda.exe -Algorithm SHA256).Hash.ToLower() + '  nexus-sonda.exe' | Out-File -Encoding ascii dist\nexus-sonda.exe.sha256"
powershell -NoProfile -Command "(Get-FileHash dist\nexus-sonda-cli.exe -Algorithm SHA256).Hash.ToLower() + '  nexus-sonda-cli.exe' | Out-File -Encoding ascii dist\nexus-sonda-cli.exe.sha256"
echo [3/3] Build OK -> dist\nexus-sonda.exe (GUI) and dist\nexus-sonda-cli.exe (console), each with a .sha256
type dist\nexus-sonda.exe.sha256
type dist\nexus-sonda-cli.exe.sha256
pause
