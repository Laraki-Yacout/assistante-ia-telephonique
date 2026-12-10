"""Calcul des créneaux libres et mise en forme des dates en français (à l'oral)."""

import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from ..config import reglages

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def fuseau() -> ZoneInfo:
    return ZoneInfo(reglages.fuseau_horaire)


def _heure(texte: str) -> time:
    m = re.fullmatch(r"\s*(\d{1,2})\s*(?:[:h]\s*(\d{2})?)?\s*", texte)
    if not m:
        raise ValueError(texte)
    return time(int(m.group(1)), int(m.group(2) or 0))


def lire_plages(texte: str) -> list[tuple[time, time]]:
    """'09:00-13:00, 15h-19h' -> [(9h, 13h), (15h, 19h)] (les plages invalides sont ignorées)."""
    plages = []
    for morceau in (texte or "").replace(";", ",").split(","):
        try:
            debut, fin = (_heure(x) for x in morceau.split("-"))
        except ValueError:
            continue
        if debut < fin:
            plages.append((debut, fin))
    return plages


def lire_jours(texte: str) -> set[int]:
    """'1,2,3,4,5' -> {1,2,3,4,5} (1 = lundi ... 7 = dimanche)."""
    return {int(x) for x in (texte or "").split(",") if x.strip().isdigit() and 1 <= int(x) <= 7}


def creneaux_libres(jours_ouverts: str, plages: str, duree_min: int, occupes: list[tuple[datetime, datetime]],
                    depuis: datetime | None = None, nb_jours: int | None = None) -> list[datetime]:
    """Tous les débuts de créneaux libres (heure locale), en évitant les périodes occupées."""
    tz = fuseau()
    depuis = (depuis or datetime.now(tz)).astimezone(tz)
    limite = depuis + timedelta(hours=1)                       # pas de rendez-vous dans l'heure
    duree = timedelta(minutes=max(5, duree_min))
    jours, plages_ = lire_jours(jours_ouverts), lire_plages(plages)
    occupes = [(a.astimezone(tz), b.astimezone(tz)) for a, b in occupes]
    libres = []
    for i in range((nb_jours or reglages.jours_creneaux) + 1):
        jour = (depuis + timedelta(days=i)).date()
        if jour.isoweekday() not in jours:
            continue
        for debut_plage, fin_plage in plages_:
            debut = datetime.combine(jour, debut_plage, tz)
            fin_p = datetime.combine(jour, fin_plage, tz)
            while debut + duree <= fin_p:
                fin = debut + duree
                if debut >= limite and not any(a < fin and debut < b for a, b in occupes):
                    libres.append(debut)
                debut = fin
    return libres


def heure_orale(d: datetime) -> str:
    return f"{d.hour}h{d.minute:02d}" if d.minute else f"{d.hour}h"


def date_orale(d: datetime) -> str:
    """'mardi 10 décembre à 10h30'"""
    d = d.astimezone(fuseau())
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} à {heure_orale(d)}"


def resume_creneaux(libres: list[datetime], max_par_jour: int = 10) -> str:
    """Liste compacte par jour, pour l'IA (« 9h, 9h30 » : 3 fois moins de mots que « neuf heures trente »,
    donc une réponse plus rapide ; l'IA les dit quand même en toutes lettres)."""
    par_jour: dict = {}
    for d in libres:
        par_jour.setdefault(d.date(), []).append(d)
    lignes = []
    for jour, liste in par_jour.items():
        premier = liste[0]
        heures = ", ".join(f"{d.hour}h{d.minute:02d}" if d.minute else f"{d.hour}h" for d in liste[:max_par_jour])
        lignes.append(f"- {JOURS[premier.weekday()]} {premier.day} {MOIS[premier.month - 1]} "
                      f"({jour.isoformat()}) : {heures}")
    return "\n".join(lignes) or "- Aucun créneau libre dans les prochains jours."
