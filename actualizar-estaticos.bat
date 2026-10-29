@echo off
cd /d "%~dp0"
"venv\Scripts\python.exe" manage.py collectstatic --noinput
if errorlevel 1 exit /b 1
echo Archivos estaticos y versiones comprimidas actualizados.
