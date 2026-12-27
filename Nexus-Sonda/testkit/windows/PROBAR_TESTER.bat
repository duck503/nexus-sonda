@echo off
rem Double-click. Asks for administrator permission and starts the test in tester mode.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0probar_windows.ps1" -Simple
