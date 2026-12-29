@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto failed

if not exist ".venv\Scripts\python.exe" (
    python --version >nul 2>&1
    if errorlevel 1 (
        py --version >nul 2>&1
        if errorlevel 1 goto no_python
        py -m venv .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 goto failed
)

echo Instalando o comprobando las dependencias de Python...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

:run_bot
echo.
echo Iniciando el bot local de plantillas...
".venv\Scripts\python.exe" main.py --template-bot
if errorlevel 1 (
    echo.
    echo El bot encontro un error. Revisa el mensaje anterior.
) else (
    echo.
    echo Captura terminada. Revisa el resultado.
)
echo.
choice /c CS /n /m "Presiona C para usar el bot otra vez o S para salir: "
if errorlevel 2 goto finished
goto run_bot

:finished
echo.
echo Bot cerrado por el usuario.
exit /b 0

:no_python
echo No se encontro Python. Instala Python para Windows y activa "Add python.exe to PATH".
echo Descarga: https://www.python.org/downloads/windows/
goto startup_failed

:failed
echo.
echo El modo local no pudo iniciarse. Revisa el error anterior.

:startup_failed
echo.
choice /c S /n /m "Presiona S cuando quieras cerrar esta ventana: "
exit /b 1
