import hmac
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import reglages
from ..database import get_db
from ..models import Client
from ..schemas import Connexion, Jeton
from ..securite import creer_jeton, verifier

router = APIRouter(prefix="/api/auth", tags=["connexion"])


# Protection contre les essais de mots de passe en série : 5 échecs en 10 minutes -> blocage temporaire
ECHECS_MAX, FENETRE = 5, 600
_echecs: dict[str, list[float]] = defaultdict(list)


def _bloque(cle: str) -> bool:
    maintenant = time.monotonic()
    _echecs[cle] = [t for t in _echecs[cle] if maintenant - t < FENETRE]
    return len(_echecs[cle]) >= ECHECS_MAX


@router.post("/connexion", response_model=Jeton)
def connexion(donnees: Connexion, request: Request, db: Session = Depends(get_db)):
    email = donnees.email.strip().lower()
    cle = f"{request.client.host if request.client else '?'}|{email}"
    if _bloque(cle):
        raise HTTPException(429, "Trop de tentatives. Réessaie dans quelques minutes.")
    try:
        return _connecter(email, donnees, db)
    except HTTPException as e:
        if e.status_code == 401:
            _echecs[cle].append(time.monotonic())
        raise


def _connecter(email: str, donnees: Connexion, db: Session) -> Jeton:
    # Administrateur (toi) : identifiants dans le fichier .env
    if email == reglages.admin_email.lower() and hmac.compare_digest(
        donnees.mot_de_passe, reglages.admin_mot_de_passe
    ):
        return Jeton(token=creer_jeton("admin", "admin"), role="admin")

    client = db.scalar(select(Client).where(Client.email == email))
    if client is None or not verifier(donnees.mot_de_passe, client.mot_de_passe_hash):
        raise HTTPException(401, "Email ou mot de passe incorrect")
    if not client.actif:
        raise HTTPException(403, "Compte désactivé")
    return Jeton(token=creer_jeton(str(client.id), "client"), role="client")
