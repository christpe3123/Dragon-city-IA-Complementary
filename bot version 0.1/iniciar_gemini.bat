@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto failed

python --version >nul 2>&1
if not errorlevel 1 set "PYTHON=python"
if not defined PYTHON (
    py --version >nul 2>&1
    if not errorlevel 1 set "PYTHON=py"
)
if not defined PYTHON goto no_python

if not exist ".venv\Scripts\python.exe" (
    echo Creando el entorno virtual...
    %PYTHON% -m venv .venv
    if errorlevel 1 goto failed
)

echo Instalando o comprobando las dependencias...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

if defined GEMINI_API_KEY (
    ".venv\Scripts\python.exe" main.py --execute --steps 10 --interval 5
    goto bot_finished
)

powershell -NoProfile -Command "$secure = Read-Host 'Ingresa tu clave API de Gemini (no se guardara)' -AsSecureString; if ($secure.Length -eq 0) { Write-Error 'La clave no puede estar vacia.'; exit 1 }; $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure); try { $env:GEMINI_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr); & '.venv\Scripts\python.exe' 'main.py' '--execute' '--steps' '10' '--interval' '5'; exit $LASTEXITCODE } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr); Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue }"

:bot_finished
if errorlevel 1 goto failed
exit /b 0

:no_python
echo No se encontro Python. Instala Python para Windows y activa "Add python.exe to PATH".
echo Descarga: https://www.python.org/downloads/windows/
pause
exit /b 1

:failed
echo.
echo Hubo un error al preparar o ejecutar el bot. Revisa el mensaje anterior.
pause
exit /b 1
