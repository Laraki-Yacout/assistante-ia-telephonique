"""Google Agenda via un « compte de service » (gratuit, sans écran de connexion).

Le cabinet partage son agenda Google avec l'adresse du compte de service
(droit « Apporter des modifications aux événements »), puis colle l'identifiant
de son agenda (souvent son adresse Gmail) dans le tableau de bord.
"""

import json
import logging
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from ..config import reglages

log = logging.getLogger("agenda")
PORTEE = ["https://www.googleapis.com/auth/calendar"]


def configure() -> bool:
    return bool(reglages.google_compte_service) and Path(reglages.google_compte_service).exists()


def email_compte_service() -> str:
    """Adresse avec laquelle le cabinet doit partager son agenda."""
    if not configure():
        return ""
    try:
        return json.loads(Path(reglages.google_compte_service).read_text(encoding="utf-8")).get("client_email", "")
    except (OSError, ValueError):
        return ""


@lru_cache(maxsize=1)
def _service():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    identifiants = service_account.Credentials.from_service_account_file(reglages.google_compte_service, scopes=PORTEE)
    return build("calendar", "v3", credentials=identifiants, cache_discovery=False)


def periodes_occupees(agenda_id: str, debut: datetime, fin: datetime) -> list[tuple[datetime, datetime]]:
    reponse = _service().freebusy().query(body={
        "timeMin": debut.isoformat(), "timeMax": fin.isoformat(), "items": [{"id": agenda_id}],
    }).execute()
    agenda = reponse.get("calendars", {}).get(agenda_id, {})
    if agenda.get("errors"):
        raise RuntimeError(f"Agenda inaccessible : {agenda['errors'][0].get('reason')}")
    return [(datetime.fromisoformat(p["start"].replace("Z", "+00:00")),
             datetime.fromisoformat(p["end"].replace("Z", "+00:00"))) for p in agenda.get("busy", [])]


def creer_evenement(agenda_id: str, debut: datetime, fin: datetime, titre: str, description: str) -> str:
    evenement = _service().events().insert(calendarId=agenda_id, body={
        "summary": titre,
        "description": description,
        "start": {"dateTime": debut.isoformat(), "timeZone": reglages.fuseau_horaire},
        "end": {"dateTime": fin.isoformat(), "timeZone": reglages.fuseau_horaire},
        # rappels pour le cabinet : notification 1 h avant, e-mail la veille
        "reminders": {"useDefault": False, "overrides": [
            {"method": "popup", "minutes": 60}, {"method": "email", "minutes": 24 * 60}]},
    }).execute()
    return evenement["id"]


def supprimer_evenement(agenda_id: str, evenement_id: str):
    _service().events().delete(calendarId=agenda_id, eventId=evenement_id).execute()


def tester(agenda_id: str) -> str:
    """Vérifie que la plateforme peut lire et écrire dans l'agenda. Renvoie son nom."""
    agenda = _service().calendars().get(calendarId=agenda_id).execute()
    return agenda.get("summary", agenda_id)
