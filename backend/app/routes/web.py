"""Appels depuis le navigateur et page de démo publique."""

import logging
import uuid as uuid_mod

from fastapi import APIRouter, Depends, WebSocket
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import reglages
from ..protection import Limiteur, ip_client
from ..database import SessionLocale, get_db
from ..models import Appel, Client
from ..schemas import ClientDemo
from ..securite import decoder_jeton
from ..telephonie.session_appel import demarrer_session
from ..telephonie.web import ConnexionWeb

router = APIRouter(tags=["navigateur"])
log = logging.getLogger("web")
_appels_en_cours = 0
# Page de démo publique : chaque visiteur a droit à 1 appel à la fois et 12 appels par heure,
# pour qu'une seule personne ne puisse pas occuper toutes les lignes ni épuiser les quotas gratuits.
_par_visiteur: dict[str, int] = {}
_appels_par_heure = Limiteur(12, 3600)


@router.get("/api/demo/clients", response_model=list[ClientDemo])
def clients_demo(db: Session = Depends(get_db)):
    """Assistantes visibles sur la page de démo publique."""
    return db.scalars(select(Client).where(Client.actif, Client.demo_publique).order_by(Client.id)).all()


@router.websocket("/ws/appel")
async def appel_navigateur(ws: WebSocket, client_id: int, type: str = "reception", nom: str = "",
                           casque: bool = False, token: str = ""):
    """Un appel complet depuis le navigateur.
    Autorisé si l'assistante est en démo publique, ou si c'est le client connecté (test depuis son espace)."""
    global _appels_en_cours
    await ws.accept()
    conn = ConnexionWeb(ws)

    with SessionLocale() as db:
        client = db.get(Client, client_id)
        jeton = decoder_jeton(token) if token else None
        proprietaire = bool(jeton and jeton.get("role") == "client" and jeton.get("sub") == str(client_id))
        if client is None or not client.actif or not (client.demo_publique or proprietaire):
            await conn.notifier({"type": "erreur", "message": "Cette assistante n'est pas disponible."})
            await conn.fermer()
            return
        if _appels_en_cours >= reglages.max_appels_web:
            await conn.notifier({"type": "erreur", "message": "Toutes les lignes sont occupées, réessaie dans une minute."})
            await conn.fermer()
            return
        visiteur = ip_client(ws)
        if not proprietaire:
            if _par_visiteur.get(visiteur, 0) >= 1:
                await conn.notifier({"type": "erreur", "message": "Vous avez déjà un appel en cours."})
                await conn.fermer()
                return
            if _appels_par_heure.atteint(visiteur):
                await conn.notifier({"type": "erreur", "message": "Vous avez fait beaucoup d'appels de démonstration. "
                                                                  "Réessayez dans une heure."})
                await conn.fermer()
                return
            _appels_par_heure.noter(visiteur)

        # sens de l'appel selon ce que fait l'assistante
        sortant = (type == "sortant" and client.appelle) or not client.recoit
        nom = nom.strip()[:60]
        appel = Appel(uuid=str(uuid_mod.uuid4()), client_id=client.id,
                      direction="sortant" if sortant else "entrant",
                      numero_appelant=f"Navigateur{f' ({nom})' if nom else ''}")
        db.add(appel)
        db.commit()
        id_appel = appel.uuid

    _appels_en_cours += 1
    if not proprietaire:
        _par_visiteur[visiteur] = _par_visiteur.get(visiteur, 0) + 1
    try:
        await demarrer_session(id_appel, conn, interruption=casque and reglages.interruption,
                               duree_max=None if proprietaire else reglages.duree_max_demo,
                               nom_interlocuteur=nom)
    finally:
        _appels_en_cours -= 1
        if not proprietaire:
            _par_visiteur[visiteur] -= 1
            if _par_visiteur[visiteur] <= 0:
                del _par_visiteur[visiteur]
