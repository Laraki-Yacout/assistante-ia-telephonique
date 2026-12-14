"""Point d'entrée de la plateforme.

Lance en même temps :
- l'API web + le tableau de bord (port 8000)
- le serveur d'appels AudioSocket pour Asterisk (port 9092)
- le planificateur d'appels sortants
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from .protection import CSP, EN_TETES_SECURITE, LimiteTaille
from fastapi.staticfiles import StaticFiles

from .config import reglages
from .database import mettre_a_jour_tables
from .routes import admin, auth, client, interne, parametres, statistiques, web
from .telephonie import sortants
from .telephonie.session_appel import gerer_connexion
from .voix import fabrique

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("plateforme")


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    mettre_a_jour_tables()
    serveur = await asyncio.start_server(gerer_connexion, reglages.audiosocket_hote, reglages.audiosocket_port)
    log.info("Serveur d'appels prêt sur le port %s", reglages.audiosocket_port)
    if reglages.precharger_modeles:
        asyncio.create_task(asyncio.to_thread(fabrique.precharger))
    planificateur = asyncio.create_task(sortants.boucle_planificateur()) if reglages.planificateur_actif else None
    yield
    if planificateur:
        planificateur.cancel()
    serveur.close()
    try:  # ne pas bloquer l'arrêt si des appels sont encore en cours
        await asyncio.wait_for(serveur.wait_closed(), timeout=3)
    except asyncio.TimeoutError:
        pass


app = FastAPI(title="Plateforme IA téléphonique", lifespan=cycle_de_vie,
              # la carte complète de l'API n'est pas offerte aux visiteurs (DOCS_API=true pour l'afficher)
              docs_url="/docs" if reglages.docs_api else None, redoc_url=None,
              openapi_url="/openapi.json" if reglages.docs_api else None)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(client.router)
app.include_router(interne.router)
app.include_router(web.router)
app.include_router(parametres.router)
app.include_router(statistiques.router)
app.include_router(statistiques.routeur_admin)


@app.get("/api/sante")
def sante():
    return {"statut": "ok"}


# Tableau de bord (fichiers statiques), à monter en dernier
TABLEAU = Path(__file__).parent.parent / "dashboard"


app.add_middleware(LimiteTaille)


@app.middleware("http")
async def pages_toujours_a_jour(request, call_next):
    """Les pages HTML ne sont jamais gardées en cache : après une mise à jour, tout le monde voit la nouvelle version."""
    reponse = await call_next(request)
    for nom, valeur in EN_TETES_SECURITE.items():
        reponse.headers.setdefault(nom, valeur)
    type_contenu = reponse.headers.get("content-type", "")
    if type_contenu.startswith(("text/html", "text/css", "text/javascript", "application/javascript")):
        reponse.headers["Cache-Control"] = "no-cache"      # revalidé à chaque fois : mises à jour visibles tout de suite
    if type_contenu.startswith("text/html"):
        reponse.headers["Content-Security-Policy"] = CSP
    return reponse


@app.get("/sante", include_in_schema=False)
def sante():
    """Pour Docker et les hébergeurs : répond tant que le serveur est en vie."""
    return {"etat": "ok"}


@app.get("/", include_in_schema=False)
def accueil():
    """Page d'accueil : démo, espace entreprise ou administration."""
    return FileResponse(TABLEAU / "accueil.html")


@app.get("/espace", include_in_schema=False)
def espace():
    """Tableau de bord (entreprise ou administrateur)."""
    return FileResponse(TABLEAU / "index.html")


app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "dashboard", html=True), name="dashboard")
