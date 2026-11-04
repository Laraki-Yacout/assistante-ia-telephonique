"""Agenda d'un client : créneaux libres et réservation.

Fonctionne même sans Google : les rendez-vous sont enregistrés dans la plateforme.
Si le client a connecté son Google Agenda, on tient aussi compte de ses événements
et chaque rendez-vous y est ajouté (avec rappels pour le cabinet).
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from ..config import reglages
from ..conversation import normaliser_numero
from ..database import SessionLocale
from ..models import Client, Contact, RendezVous
from . import google
from .creneaux import creneaux_libres, date_orale, fuseau, resume_creneaux

log = logging.getLogger("agenda")


@dataclass
class Reservation:
    ok: bool
    message: str
    rdv_id: int | None = None


def _utc(d: datetime) -> datetime:
    """Les dates sont enregistrées en UTC (SQLite les renvoie sans fuseau)."""
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


def _occupes(db, client: Client, depuis: datetime, jusqua: datetime) -> list[tuple[datetime, datetime]]:
    occupes = [(_utc(r.debut), _utc(r.fin)) for r in db.scalars(select(RendezVous).where(
        RendezVous.client_id == client.id, RendezVous.statut == "confirme",
        RendezVous.fin > _utc(depuis), RendezVous.debut < _utc(jusqua)))]
    if client.google_agenda_id and google.configure():
        try:
            occupes += google.periodes_occupees(client.google_agenda_id, depuis, jusqua)
        except Exception as e:
            log.error("Google Agenda indisponible pour %s : %s", client.nom, e)
    return occupes


def creneaux(client_id: int, depuis: datetime | None = None) -> list[datetime]:
    with SessionLocale() as db:
        client = db.get(Client, client_id)
        depuis = depuis or datetime.now(fuseau())
        jusqua = depuis + timedelta(days=reglages.jours_creneaux + 1)
        return creneaux_libres(client.jours_ouverts, client.plages_horaires, client.rdv_duree,
                               _occupes(db, client, depuis, jusqua), depuis)


def texte_pour_ia(client_id: int, numero_appelant: str = "", depuis: datetime | None = None) -> str:
    """Instructions et créneaux libres ajoutés au scénario quand la prise de RDV est activée."""
    maintenant_local = (depuis or datetime.now(fuseau())).astimezone(fuseau())
    with SessionLocale() as db:
        duree = db.get(Client, client_id).rdv_duree
    numero = normaliser_numero(numero_appelant) or ""
    info_numero = (f"- Le numéro qui appelle est le {numero} : demande si on peut l'utiliser pour le rendez-vous.\n"
                   if len(numero) >= 8 else "- Demande le numéro de téléphone de la personne.\n")
    return f"""

=== AGENDA : PRISE DE RENDEZ-VOUS ===
Nous sommes le {date_orale(maintenant_local)}. Durée d'un rendez-vous : {duree} minutes.
Créneaux LIBRES (ne propose jamais d'autre horaire) :
{resume_creneaux(creneaux(client_id, depuis))}

Pour prendre un rendez-vous :
- Propose 2 ou 3 créneaux à la fois, pas plus, en commençant par les plus proches de ce que veut la personne.
- Il te faut : le nom de la personne, son numéro de téléphone, le motif, et son accord sur le créneau.
{info_numero}- Quand la personne a accepté un créneau, confirme-lui le rendez-vous à voix haute, puis écris À LA FIN
  de ta réponse, exactement sur ce modèle (ce texte entre crochets n'est pas lu, il sert à réserver) :
  [RDV: AAAA-MM-JJ HH:MM | Nom Prénom | numéro | motif]
  Exemple : [RDV: 2026-12-15 10:30 | Karim El Idrissi | 0661234567 | détartrage]
- N'écris ce code qu'une seule fois par rendez-vous.
"""


ACTION_RDV = re.compile(r"^RDV\s*:\s*(\d{4}-\d{2}-\d{2})[ T](\d{1,2})[:h](\d{2})\s*\|\s*([^|]*)\|\s*([^|]*)\|?\s*(.*)$",
                        re.IGNORECASE | re.DOTALL)


def lire_action_rdv(action: str) -> dict | None:
    """'RDV: 2026-12-15 10:30 | Karim | 0661... | détartrage' -> dict, ou None si ce n'est pas un RDV."""
    m = ACTION_RDV.match(action.strip())
    if not m:
        return None
    jour, h, mn, nom, tel, motif = m.groups()
    try:
        debut = datetime.fromisoformat(f"{jour}T{int(h):02d}:{mn}").replace(tzinfo=fuseau())
    except ValueError:
        return None
    return {"debut": debut, "nom": nom.strip(), "telephone": normaliser_numero(tel) or "", "motif": motif.strip()}


def reserver(client_id: int, debut: datetime, nom: str, telephone: str, motif: str,
             appel_id: int | None = None, source: str = "appel_recu") -> Reservation:
    """Réserve le créneau s'il est toujours libre : plateforme + Google Agenda + rappel la veille."""
    with SessionLocale() as db:
        client = db.get(Client, client_id)
        fin = debut + timedelta(minutes=client.rdv_duree)
        libres = creneaux_libres(client.jours_ouverts, client.plages_horaires, client.rdv_duree,
                                 _occupes(db, client, debut - timedelta(hours=1), fin + timedelta(hours=1)),
                                 depuis=min(datetime.now(fuseau()), debut - timedelta(hours=2)),
                                 nb_jours=(debut.date() - datetime.now(fuseau()).date()).days + 1)
        if debut not in libres or debut < datetime.now(fuseau()):
            return Reservation(False, f"Le créneau du {date_orale(debut)} n'est pas disponible.")

        rdv = RendezVous(client_id=client.id, appel_id=appel_id, debut=_utc(debut), fin=_utc(fin),
                         nom=nom[:200], telephone=telephone[:30], motif=motif[:300], source=source)
        db.add(rdv)
        db.flush()

        if client.google_agenda_id and google.configure():
            try:
                rdv.google_evenement_id = google.creer_evenement(
                    client.google_agenda_id, debut, fin, f"RDV {nom} — {motif}".strip(" —"),
                    f"Pris par l'assistante IA.\nNom : {nom}\nTéléphone : {telephone}\nMotif : {motif}")
            except Exception as e:
                log.error("Événement Google non créé (%s) : le RDV reste enregistré dans la plateforme", e)

        # rappel au client la veille, par un appel de l'IA
        veille = debut - timedelta(days=1)
        if client.rappel_veille and client.appelle and len(telephone) >= 8 and veille > datetime.now(fuseau()):
            rdv.rappel_statut, rdv.rappel_prevu_le = "prevu", _utc(veille)
            db.add(Contact(client_id=client.id, nom=nom, numero=telephone, planifie_le=_utc(veille), rendez_vous_id=rdv.id,
                           details=f"Rappel de rendez-vous : {date_orale(debut)}. Motif : {motif or 'non précisé'}."))
        db.commit()
        log.info("Rendez-vous réservé pour %s : %s (%s)", client.nom, date_orale(debut), nom)
        return Reservation(True, f"Rendez-vous réservé le {date_orale(debut)}.", rdv.id)


def annuler(rdv_id: int, par: str = "cabinet", deplace: bool = False) -> Reservation:
    """Annule un rendez-vous (plateforme + Google Agenda) et le rappel prévu la veille.
    par : « client » (pendant un appel) ou « cabinet » (depuis le tableau de bord)."""
    with SessionLocale() as db:
        rdv = db.get(RendezVous, rdv_id)
        if rdv is None or rdv.statut == "annule":
            return Reservation(False, "Ce rendez-vous n'existe pas ou est déjà annulé.")
        rdv.statut, rdv.annule_par = "annule", par
        if par == "client":
            rdv.rappel_statut = "deplace" if deplace else "annule"
        client = rdv.client
        if rdv.google_evenement_id and client.google_agenda_id and google.configure():
            try:
                google.supprimer_evenement(client.google_agenda_id, rdv.google_evenement_id)
            except Exception as e:
                log.error("Événement Google non supprimé : %s", e)
        for contact in db.scalars(select(Contact).where(Contact.rendez_vous_id == rdv.id,
                                                        Contact.statut.in_(("a_appeler", "sans_reponse")))):
            contact.statut = "annule"
        db.commit()
        return Reservation(True, f"Le rendez-vous du {date_orale(_utc(rdv.debut))} est annulé.", rdv.id)


def maj_rappel(rdv_id: int | None, statut: str, seulement_si: tuple[str, ...] | None = None):
    """Met à jour le statut du rappel de la veille d'un rendez-vous."""
    if rdv_id is None:
        return
    with SessionLocale() as db:
        rdv = db.get(RendezVous, rdv_id)
        if rdv is not None and (seulement_si is None or rdv.rappel_statut in seulement_si):
            rdv.rappel_statut = statut
            db.commit()


def confirmer(rdv_id: int) -> Reservation:
    """Le client a confirmé son rendez-vous lors du rappel."""
    maj_rappel(rdv_id, "confirme")
    return Reservation(True, "Le client a confirmé son rendez-vous.", rdv_id)
