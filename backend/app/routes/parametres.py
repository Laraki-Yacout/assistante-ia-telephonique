"""Paramètres du client : notifications, transfert vers un humain, mot de passe."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import notifications
from ..conversation import normaliser_numero
from ..database import get_db
from ..models import Client
from ..securite import client_connecte, hasher, verifier

router = APIRouter(prefix="/api/moi/parametres", tags=["paramètres"])


class ParametresSortie(BaseModel):
    notif_actif: bool
    notif_email: str
    telegram_lie: bool
    email_disponible: bool          # la plateforme a un serveur d'e-mail configuré
    telegram_disponible: bool       # la plateforme a un bot Telegram configuré
    bot_telegram: str
    code_telegram: str
    numero_transfert: str


class ParametresModif(BaseModel):
    notif_actif: bool | None = None
    notif_email: str | None = Field(default=None, max_length=200)
    numero_transfert: str | None = Field(default=None, max_length=30)


class MotDePasseModif(BaseModel):
    ancien: str
    nouveau: str = Field(min_length=8, max_length=200)


def _sortie(client: Client) -> ParametresSortie:
    tg = notifications.telegram_disponible()
    return ParametresSortie(
        notif_actif=client.notif_actif, notif_email=client.notif_email or "", telegram_lie=bool(client.notif_telegram),
        email_disponible=notifications.email_disponible(), telegram_disponible=tg,
        bot_telegram=notifications.nom_du_bot() if tg else "", code_telegram=notifications.code_liaison(client.id),
        numero_transfert=client.numero_transfert or "")


@router.get("", response_model=ParametresSortie)
def mes_parametres(client: Client = Depends(client_connecte)):
    return _sortie(client)


@router.put("", response_model=ParametresSortie)
def modifier_parametres(donnees: ParametresModif, client: Client = Depends(client_connecte),
                        db: Session = Depends(get_db)):
    if donnees.notif_actif is not None:
        client.notif_actif = donnees.notif_actif
    if donnees.notif_email is not None:
        email = donnees.notif_email.strip()
        if email and ("@" not in email or "." not in email.split("@")[-1]):
            raise HTTPException(400, "Adresse e-mail invalide")
        client.notif_email = email
    if donnees.numero_transfert is not None:
        numero = normaliser_numero(donnees.numero_transfert) or ""
        if donnees.numero_transfert.strip() and len(numero) < 8:
            raise HTTPException(400, "Numéro de transfert invalide")
        client.numero_transfert = numero
    db.commit()
    return _sortie(client)


@router.post("/telegram/lier", response_model=ParametresSortie)
async def lier_telegram(client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    if not notifications.telegram_disponible():
        raise HTTPException(400, "Telegram n'est pas configuré sur la plateforme.")
    try:
        chat = await asyncio.to_thread(notifications.trouver_chat, client.id)
    except Exception as e:
        raise HTTPException(503, f"Telegram ne répond pas : {e}")
    if not chat:
        raise HTTPException(404, "Code introuvable : envoie bien le code au bot, puis réessaie.")
    client.notif_telegram = chat
    db.commit()
    return _sortie(client)


@router.delete("/telegram", response_model=ParametresSortie)
def delier_telegram(client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    client.notif_telegram = ""
    db.commit()
    return _sortie(client)


@router.post("/notifications/tester")
async def tester_notifications(client: Client = Depends(client_connecte)):
    texte = (f"✅ Test réussi : {client.nom_assistante} vous enverra ici le résumé de chaque appel, "
             "les rendez-vous pris et les questions à rappeler.")
    envoyes, erreurs = [], []
    if client.notif_email and notifications.email_disponible():
        try:
            await asyncio.to_thread(notifications.envoyer_email, client.notif_email, "Test de notification", texte)
            envoyes.append("e-mail")
        except Exception as e:
            erreurs.append(f"e-mail : {e}")
    if client.notif_telegram and notifications.telegram_disponible():
        try:
            await asyncio.to_thread(notifications.envoyer_telegram, client.notif_telegram, texte)
            envoyes.append("Telegram")
        except Exception as e:
            erreurs.append(f"Telegram : {e}")
    if not envoyes and not erreurs:
        raise HTTPException(400, "Aucun canal configuré : indique un e-mail ou relie Telegram.")
    if erreurs:
        raise HTTPException(503, "Échec — " + " ; ".join(erreurs))
    return {"message": "Message de test envoyé par " + " et ".join(envoyes) + "."}


@router.post("/mot-de-passe", status_code=204)
def changer_mot_de_passe(donnees: MotDePasseModif, client: Client = Depends(client_connecte),
                         db: Session = Depends(get_db)):
    if not verifier(donnees.ancien, client.mot_de_passe_hash):
        raise HTTPException(400, "Mot de passe actuel incorrect")
    client.mot_de_passe_hash = hasher(donnees.nouveau)
    db.commit()
