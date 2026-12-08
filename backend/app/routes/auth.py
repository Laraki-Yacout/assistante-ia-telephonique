import hmac
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import admin_mot_de_passe_valable, reglages
from ..database import get_db
from ..models import Client
from ..schemas import Connexion, Jeton
from ..protection import Limiteur, ip_client
from ..securite import creer_jeton, hasher, verifier

router = APIRouter(prefix="/api/auth", tags=["connexion"])


# Protection contre les essais de mots de passe en série : 5 échecs en 10 minutes -> blocage temporaire
ECHECS_MAX, FENETRE = 5, 600
_echecs = Limiteur(ECHECS_MAX, FENETRE)
log = logging.getLogger("securite")
_HASH_FACTICE = hasher("mot-de-passe-factice-pour-egaliser-le-temps")


@router.post("/connexion", response_model=Jeton)
def connexion(donnees: Connexion, request: Request, db: Session = Depends(get_db)):
    email = donnees.email.strip().lower()
    cle = f"{ip_client(request)}|{email}"
    if _echecs.atteint(cle):
        raise HTTPException(429, "Trop de tentatives. Réessaie dans quelques minutes.")
    try:
        return _connecter(email, donnees, db)
    except HTTPException as e:
        if e.status_code == 401:
            _echecs.noter(cle)
            log.warning("Échec de connexion pour %s depuis %s", email, ip_client(request))
        raise


def _connecter(email: str, donnees: Connexion, db: Session) -> Jeton:
    # Administrateur (toi) : identifiants dans le fichier .env
    if email == reglages.admin_email.lower():
        if not admin_mot_de_passe_valable():
            # mot de passe d'exemple ou trop court : l'administration reste fermée tant qu'il n'est pas changé
            raise HTTPException(403, "Administration fermée : choisis un vrai mot de passe (8 caractères minimum) "
                                     "pour ADMIN_MOT_DE_PASSE dans le fichier .env, puis relance la plateforme.")
        if not hmac.compare_digest(donnees.mot_de_passe.encode(), reglages.admin_mot_de_passe.encode()):
            raise HTTPException(401, "Email ou mot de passe incorrect")
        return Jeton(token=creer_jeton("admin", "admin"), role="admin")

    client = db.scalar(select(Client).where(Client.email == email))
    if client is None:
        verifier(donnees.mot_de_passe, _HASH_FACTICE)     # même durée de réponse : on ne devine pas les comptes
        raise HTTPException(401, "Email ou mot de passe incorrect")
    if not verifier(donnees.mot_de_passe, client.mot_de_passe_hash):
        raise HTTPException(401, "Email ou mot de passe incorrect")
    if not client.actif:
        raise HTTPException(403, "Compte désactivé")
    return Jeton(token=creer_jeton(str(client.id), "client"), role="client")
