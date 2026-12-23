@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Peneira Links: abrindo a triagem no navegador... (feche esta janela para desligar)
.venv\Scripts\python.exe scripts\run_ui.py
pause
