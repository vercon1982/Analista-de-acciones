@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
title Radar de Acciones
cd /d "%~dp0"

python --version >nul 2>nul || (
  echo Falta Python. Instala Python 3.12 desde https://www.python.org/downloads/
  echo marcando la casilla "Add python.exe to PATH", y vuelve a abrir este archivo.
  goto error
)
where npm >nul 2>nul || (
  echo Falta Node.js. Instalalo desde https://nodejs.org/ con la version LTS
  echo y vuelve a abrir este archivo.
  goto error
)

if not exist ".venv\Scripts\python.exe" (
  echo Preparando la app por primera vez...
  python -m venv .venv || goto error
)
.venv\Scripts\python -c "import fastapi, uvicorn, yfinance" 2>nul || (
  .venv\Scripts\python -m pip install -q --disable-pip-version-check -r backend\requirements.txt || goto error
)
if not exist "frontend\node_modules" (
  echo Instalando la parte visual...
  call npm --prefix frontend ci || goto error
)
echo Arrancando...
call npm --prefix frontend run build >nul || goto error
.venv\Scripts\python backend\run.py %* || goto error
exit /b 0

:error
echo.
echo Algo ha fallado. Copia el texto de esta ventana: sirve para pedir ayuda, a quien te eche una mano o a Claude.
pause
exit /b 1
