@echo off
chcp 65001 >nul
title Assistante IA - serveur (ferme cette fenetre pour arreter)
cd /d "%~dp0backend"
if not exist venv\Scripts\activate.bat (
  echo  Lance d'abord installer.bat
  pause
  exit /b 1
)
call venv\Scripts\activate.bat
echo.
echo  Le site demarre...
echo    Accueil         : http://localhost:8000   (demo, espace entreprise, administration)
echo    Page de demo    : http://localhost:8000/demo.html
echo.
echo  Laisse cette fenetre ouverte. Pour arreter : ferme-la ou Ctrl + C.
echo.
start "" cmd /c "timeout /t 5 >nul & start http://localhost:8000"
python -m uvicorn app.main:app --port 8000
pause
