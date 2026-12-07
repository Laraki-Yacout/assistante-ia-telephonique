"""Statistiques des appels et exports CSV (volet « données » du projet).

Chaque appel est classé automatiquement à la fin (motif, sentiment, résultat) : on peut ainsi
suivre l'activité, les heures de pointe, les motifs d'appel et la satisfaction.
"""

import csv
import io
from collections import Counter
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agenda.creneaux import fuseau, lire_jours, lire_plages
from ..database import get_db
from ..models import Appel, Client, Contact, QuestionSansReponse, RendezVous
from ..securite import client_connecte

router = APIRouter(prefix="/api/moi", tags=["statistiques"])


class Jour(BaseModel):
    date: str
    recus: int
    emis: int


class Compte(BaseModel):
    nom: str
    nombre: int


class Indicateurs(BaseModel):
    appels: int
    recus: int
    emis: int
    duree_moyenne: int              # secondes
    taux_rdv: float                 # % des appels qui se terminent par un rendez-vous
    taux_autonomie: float           # % des appels réglés sans transfert vers un humain
    satisfaction: float | None      # % de sentiments positifs parmi les appels analysés
    rdv_pris: int
    questions_ouvertes: int
    hors_horaires: int              # appels reçus quand l'entreprise est fermée (normalement perdus)
    minutes_ia: int                 # temps de téléphone pris en charge par l'IA


class Statistiques(BaseModel):
    jours: int
    indicateurs: Indicateurs
    par_jour: list[Jour]
    par_heure: list[int]            # 24 valeurs (heure locale)
    motifs: list[Compte]
    sentiments: dict[str, int]
    resultats: dict[str, int]
    langues: dict[str, int]
    issues: dict[str, int]          # résultats des appels sortants (commandes confirmées, annulées...)


def _utc(d: datetime) -> datetime:
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d


def _pourcentage(a: int, b: int) -> float:
    return round(100 * a / b, 1) if b else 0.0


@router.get("/statistiques/detail", response_model=Statistiques)
def statistiques_detaillees(jours: int = Query(30, ge=1, le=365), client: Client = Depends(client_connecte),
                            db: Session = Depends(get_db)):
    tz = fuseau()
    # la période commence à minuit (heure locale) : le total des indicateurs = la somme du graphique par jour
    debut_local = datetime.combine(datetime.now(tz).date() - timedelta(days=jours - 1), time.min, tzinfo=tz)
    depuis = debut_local.astimezone(timezone.utc)
    appels = db.scalars(select(Appel).where(Appel.client_id == client.id, Appel.statut == "termine",
                                            Appel.debut >= depuis)).all()

    aujourdhui = datetime.now(tz).date()
    par_jour = {(aujourdhui - timedelta(days=i)).isoformat(): [0, 0] for i in range(jours - 1, -1, -1)}
    par_heure = [0] * 24
    for a in appels:
        local = _utc(a.debut).astimezone(tz)
        cle = local.date().isoformat()
        if cle in par_jour:
            par_jour[cle][1 if a.direction == "sortant" else 0] += 1
        if a.direction == "entrant":
            par_heure[local.hour] += 1

    # l'entreprise est-elle ouverte à cette heure ? (horaires de l'agenda)
    jours_ouverts, plages = lire_jours(client.jours_ouverts), lire_plages(client.plages_horaires)

    def ferme(d: datetime) -> bool:
        local = _utc(d).astimezone(tz)
        if local.isoweekday() not in jours_ouverts:
            return True
        return not any(debut <= local.time() < fin for debut, fin in plages)

    hors_horaires = sum(1 for a in appels if a.direction == "entrant" and ferme(a.debut))
    issues = Counter(c.issue for c in db.scalars(select(Contact).where(
        Contact.client_id == client.id, Contact.issue.is_not(None),
        Contact.dernier_essai >= depuis)).all())
    langues = Counter(a.langue or "fr" for a in appels)

    analyses = [a for a in appels if a.sentiment]
    sentiments = Counter(a.sentiment for a in analyses)
    resultats = Counter(a.resultat or "non_classe" for a in appels)
    motifs = Counter(a.motif for a in appels if a.motif)
    recus = sum(1 for a in appels if a.direction == "entrant")
    rdv_pris = db.scalar(select(func.count()).select_from(RendezVous).where(
        RendezVous.client_id == client.id, RendezVous.cree_le >= depuis)) or 0
    questions = db.scalar(select(func.count()).select_from(QuestionSansReponse).where(
        QuestionSansReponse.client_id == client.id, QuestionSansReponse.statut == "ouverte")) or 0

    return Statistiques(
        jours=jours,
        indicateurs=Indicateurs(
            appels=len(appels), recus=recus, emis=len(appels) - recus,
            duree_moyenne=round(sum(a.duree_secondes for a in appels) / len(appels)) if appels else 0,
            taux_rdv=_pourcentage(resultats.get("rdv_pris", 0), len(appels)),
            taux_autonomie=_pourcentage(len(appels) - resultats.get("transfere", 0), len(appels)),
            satisfaction=_pourcentage(sentiments.get("positif", 0), len(analyses)) if analyses else None,
            rdv_pris=rdv_pris, questions_ouvertes=questions, hors_horaires=hors_horaires,
            minutes_ia=round(sum(a.duree_secondes for a in appels) / 60)),
        par_jour=[Jour(date=d, recus=v[0], emis=v[1]) for d, v in par_jour.items()],
        par_heure=par_heure,
        motifs=[Compte(nom=m, nombre=n) for m, n in motifs.most_common(8)],
        sentiments={k: sentiments.get(k, 0) for k in ("positif", "neutre", "negatif")},
        resultats=dict(resultats),
        langues=dict(langues),
        issues=dict(issues),
    )


def _cellule(valeur):
    """Un texte qui commence par = + - @ serait exécuté comme une formule par Excel (injection de formule) :
    les résumés et les noms viennent en partie des appelants, on les neutralise."""
    if isinstance(valeur, str) and valeur[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + valeur
    return valeur


def _csv(nom: str, entetes: list[str], lignes: list[list]) -> Response:
    """CSV lisible directement par Excel (séparateur « ; », encodage UTF-8 avec BOM)."""
    tampon = io.StringIO()
    ecrivain = csv.writer(tampon, delimiter=";")
    ecrivain.writerow(entetes)
    ecrivain.writerows([[_cellule(v) for v in ligne] for ligne in lignes])
    return Response("﻿" + tampon.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nom}"'})


def _local(d: datetime | None) -> str:
    return _utc(d).astimezone(fuseau()).strftime("%d/%m/%Y %H:%M") if d else ""


@router.get("/export/appels.csv")
def exporter_appels(client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    appels = db.scalars(select(Appel).where(Appel.client_id == client.id, Appel.statut != "en_attente")
                        .order_by(Appel.debut.desc())).all()
    return _csv("appels.csv",
                ["date", "sens", "numero", "statut", "duree_secondes", "motif", "sentiment", "resultat", "transfere_vers", "resume"],
                [[_local(a.debut), "émis" if a.direction == "sortant" else "reçu", a.numero_appelant or "", a.statut,
                  a.duree_secondes, a.motif or "", a.sentiment or "", a.resultat or "", a.transfert_vers or "",
                  a.resume or ""] for a in appels])


@router.get("/export/rendez-vous.csv")
def exporter_rendez_vous(client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    rdvs = db.scalars(select(RendezVous).where(RendezVous.client_id == client.id).order_by(RendezVous.debut)).all()
    return _csv("rendez-vous.csv",
                ["debut", "nom", "telephone", "motif", "statut", "annule_par", "reserve_le", "source", "rappel"],
                [[_local(r.debut), r.nom, r.telephone, r.motif, r.statut, r.annule_par or "", _local(r.cree_le),
                  r.source, r.rappel_statut] for r in rdvs])
