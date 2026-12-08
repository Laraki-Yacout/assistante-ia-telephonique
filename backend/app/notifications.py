"""Notifications gratuites envoyées au client après chaque appel : e-mail (SMTP) et Telegram.

- E-mail : n'importe quel compte SMTP (ex. Gmail avec un « mot de passe d'application »).
- Telegram : un bot gratuit créé avec @BotFather. Le client relie son Telegram en envoyant
  un code au bot depuis l'onglet Paramètres (aucune manipulation technique).
"""

import hashlib
import hmac
import json
import logging
import smtplib
import urllib.parse
import urllib.request
from email.message import EmailMessage
from functools import lru_cache

from sqlalchemy import select

from .agenda.creneaux import date_orale
from .config import reglages
from .database import SessionLocale
from .models import Appel, Client, QuestionSansReponse, RendezVous

log = logging.getLogger("notifications")


# ------------------------------------------------------------ canaux
def email_disponible() -> bool:
    return bool(reglages.smtp_hote and reglages.smtp_utilisateur and reglages.smtp_mot_de_passe)


def telegram_disponible() -> bool:
    return bool(reglages.telegram_bot_token)


def envoyer_email(destinataire: str, sujet: str, texte: str):
    message = EmailMessage()
    message["From"] = reglages.smtp_expediteur or reglages.smtp_utilisateur
    message["To"] = destinataire
    message["Subject"] = sujet
    message.set_content(texte)
    with smtplib.SMTP(reglages.smtp_hote, reglages.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        smtp.login(reglages.smtp_utilisateur, reglages.smtp_mot_de_passe)
        smtp.send_message(message)


def _telegram(methode: str, **params) -> dict:
    url = f"https://api.telegram.org/bot{reglages.telegram_bot_token}/{methode}"
    donnees = urllib.parse.urlencode(params).encode() if params else None
    with urllib.request.urlopen(url, data=donnees, timeout=15) as rep:
        return json.loads(rep.read())


def envoyer_telegram(chat_id: str, texte: str):
    _telegram("sendMessage", chat_id=chat_id, text=texte[:4000])


@lru_cache(maxsize=1)
def nom_du_bot() -> str:
    try:
        return _telegram("getMe")["result"]["username"]
    except Exception as e:
        log.error("Bot Telegram inaccessible : %s", e)
        return ""


def code_liaison(client_id: int) -> str:
    """Code à envoyer au bot pour relier son Telegram (propre à chaque client)."""
    empreinte = hmac.new(reglages.cle_secrete.encode(), f"telegram-{client_id}".encode(),
                         hashlib.sha256).hexdigest()[:10].upper()
    return f"LIER-{client_id}-{empreinte}"


def trouver_chat(client_id: int) -> str | None:
    """Cherche, dans les derniers messages reçus par le bot, celui qui contient le code du client."""
    code = code_liaison(client_id)
    for maj in reversed(_telegram("getUpdates").get("result", [])):
        msg = maj.get("message") or {}
        if code in (msg.get("text") or ""):
            return str(msg["chat"]["id"])
    return None


# ------------------------------------------------------------ message de fin d'appel
def texte_appel(appel_id: int) -> tuple[Client, str, str] | None:
    with SessionLocale() as db:
        appel = db.get(Appel, appel_id)
        if appel is None:
            return None
        client = appel.client
        sens = "émis par l'assistante" if appel.direction == "sortant" else "reçu"
        qui = appel.numero_appelant or "numéro masqué"
        minutes, secondes = divmod(appel.duree_secondes, 60)
        lignes = [f"📞 Appel {sens} — {qui} ({minutes} min {secondes:02d})", ""]
        if appel.resume:
            lignes += ["📝 " + appel.resume, ""]
        for rdv in db.scalars(select(RendezVous).where(RendezVous.appel_id == appel.id)):
            lignes.append(f"📅 Rendez-vous réservé : {date_orale(rdv.debut)} — {rdv.nom}, {rdv.telephone}"
                          + (f" ({rdv.motif})" if rdv.motif else ""))
        for q in db.scalars(select(QuestionSansReponse).where(QuestionSansReponse.appel_id == appel.id)):
            lignes.append(f"❓ Question sans réponse : « {q.question} » — à rappeler.")
        if appel.transfert_vers:
            lignes.append(f"↪️ Appel transféré vers le {appel.transfert_vers}.")
        sujet = f"[{client.nom_assistante}] Appel {sens} — {qui}"
        db.expunge(client)
        return client, sujet, "\n".join(lignes).strip()


def notifier_fin_appel(appel_id: int):
    """Envoie le résumé de l'appel au client, sur les canaux qu'il a choisis. Ne lève jamais d'erreur."""
    try:
        resultat = texte_appel(appel_id)
        if resultat is None:
            return
        client, sujet, texte = resultat
        if not client.notif_actif:
            return
        if client.notif_email and email_disponible():
            envoyer_email(client.notif_email, sujet, texte)
        if client.notif_telegram and telegram_disponible():
            envoyer_telegram(client.notif_telegram, texte)
    except Exception:
        log.exception("Notification de l'appel %s impossible", appel_id)
