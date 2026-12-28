@echo off
setlocal enabledelayedexpansion
echo ============================================================
echo   QUANT - Building Standalone Windows QUANT.exe (Free)
echo ============================================================

echo [1/3] Building React frontend...
cd frontend
call npm install --no-audit --no-fund
call npm run build
cd ..

echo [2/3] Installing Python dependencies + PyInstaller + pywebview...
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt pyinstaller pywebview

echo [3/3] Packaging QUANT.exe (no console window, single desktop window)...
pyinstaller --noconfirm --clean --onefile --noconsole --name QUANT ^
  --paths backend ^
  --add-data "frontend\dist;frontend\dist" ^
  --collect-all webview ^
  --hidden-import webview ^
  --hidden-import uvicorn.logging ^
  --hidden-import uvicorn.loops.auto ^
  --hidden-import uvicorn.protocols.http.auto ^
  --hidden-import uvicorn.protocols.websockets.auto ^
  --hidden-import uvicorn.protocols.websockets.websockets_impl ^
  --hidden-import websockets ^
  --hidden-import uvicorn.lifespan.on ^
  desktop_app.py

echo.
echo DONE! Your standalone executable is at: dist\QUANT.exe
pause
