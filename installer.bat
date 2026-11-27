@echo off
chcp 65001 >nul
title Installation - Assistante IA telephonique
cd /d "%~dp0backend"
echo.
echo  === Installation de l'assistante IA ===
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo  Python n'est pas installe. Telecharge-le sur https://www.python.org/downloads/
  echo  et coche "Add python.exe to PATH" pendant l'installation.
  pause
  exit /b 1
)
if not exist venv\Scripts\activate.bat (
  echo  Creation de l'environnement Python...
  python -m venv venv
)
call venv\Scripts\activate.bat
echo  Installation des bibliotheques (quelques minutes la premiere fois)...
python -m pip install --upgrade pip -q
pip install -r requirements.txt -q
if errorlevel 1 (
  echo  L'installation a echoue. Verifie ta connexion internet puis relance installer.bat.
  pause
  exit /b 1
)
if not exist "..\.env" (
  copy "..\.env.example" "..\.env" >nul
  echo.
  echo  Fichier .env cree. Colle ta cle gratuite GROQ_CLE ^(console.groq.com/keys^), puis enregistre.
  notepad "..\.env"
)
echo  Mise a jour de la base et des comptes de demonstration...
python -m app.demo --reinitialiser
echo.
echo  Installation terminee ! Double-clique sur lancer.bat pour demarrer.
echo.
pause
