@echo off
chcp 65001 >nul
title Assistante IA - lien public
cd /d "%~dp0"
where cloudflared >nul 2>nul
if errorlevel 1 (
  echo  Installation de cloudflared, outil gratuit de Cloudflare pour creer un lien public...
  winget install --id Cloudflare.cloudflared -e --accept-source-agreements --accept-package-agreements
  echo.
  echo  Ferme cette fenetre et relance mettre_en_ligne.bat.
  pause
  exit /b 0
)
start "Assistante IA - serveur" "%~dp0lancer.bat"
timeout /t 6 >nul
echo.
echo  Ton lien public va s'afficher ci-dessous : cherche la ligne en https://....trycloudflare.com
echo  Partage ce lien tel quel : les visiteurs arrivent sur la page d'accueil. Il marche tant que ce PC reste allume.
echo.
cloudflared tunnel --url http://localhost:8000
pause
