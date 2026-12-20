@echo off
rem Doble clic. Pide permiso de administrador y lanza la prueba en modo tester.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0probar_windows.ps1" -Simple
