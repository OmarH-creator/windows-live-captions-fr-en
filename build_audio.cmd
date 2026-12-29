@echo off
setlocal
cd /d "%~dp0"
cl /nologo /MT /EHsc /O2 audio.cpp mmdevapi.lib ole32.lib /Fe:audio.exe
exit /b %errorlevel%
