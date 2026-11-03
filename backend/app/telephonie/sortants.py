"""Appels sortants : l'IA appelle les contacts des clients, un par un.

Le planificateur tourne en arrière-plan. Toutes les quelques secondes il :
  1. marque « sans réponse » les appels qui sonnent depuis trop longtemps ;
  2. lance de nouveaux appels pour les clients dont la campagne est active,
     pendant leurs horaires autorisés, sans dépasser le nombre d'appels simultanés.

Quand la personne décroche, Asterisk ouvre une connexion AudioSocket avec
l'identifiant de l'appel, et la conversation se déroule comme un appel reçu.
"""

import asyncio
import logging
import threading
import uuid as uuid_mod
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select

from ..config import reglages
from ..database import SessionLocale
from ..models import APPELS, LES_DEUX, Appel, Client, Contact, RendezVous

log = logging.getLogger("sortants")


# ------------------------------------------------------------ lanceurs
class LanceurAMI:
    """Demande à Asterisk de composer le numéro (Asterisk Manager Interface)."""

    async def lancer(self, id_appel: str, numero: str):
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(reglages.ami_hote, reglages.ami_port), timeout=5)
        try:
            await reader.readline()  # bannière « Asterisk Call Manager »
            await self._action(reader, writer, Action="Login",
                               Username=reglages.ami_utilisateur, Secret=reglages.ami_secret)
            await self._action(reader, writer, Action="Originate",
                               Channel=reglages.canal_sortant.format(numero=numero),
                               Context="sortants", Exten="s", Priority="1",
                               Variable=f"ID_APPEL={id_appel}",
                               Timeout=str(reglages.delai_sonnerie * 1000), Async="true")
            writer.write(b"Action: Logoff\r\n\r\n")
            await writer.drain()
        finally:
            writer.close()

    @staticmethod
    async def _action(reader, writer, **champs):
        writer.write("".join(f"{k}: {v}\r\n" for k, v in champs.items()).encode() + b"\r\n")
        await writer.drain()
        reponse = {}
        while True:  # lit jusqu'à la ligne vide qui termine la réponse
            ligne = (await asyncio.wait_for(reader.readline(), timeout=5)).decode().strip()
            if not ligne:
                if reponse:
                    break
                continue
            cle, _, valeur = ligne.partition(":")
            reponse[cle.strip()] = valeur.strip()
        if reponse.get("Response") != "Success":
            raise RuntimeError(f"Asterisk a refusé {champs['Action']} : {reponse.get('Message')}")


class LanceurSimulateur:
    """Sans Asterisk : les appels « sonnent » dans outils/simuler_appel.py --recevoir."""

    def __init__(self):
        self._verrou = threading.Lock()
        self._en_attente: OrderedDict[str, str] = OrderedDict()

    async def lancer(self, id_appel: str, numero: str):
        with self._verrou:
            self._en_attente[id_appel] = numero

    def prendre(self) -> tuple[str, str] | None:
        with self._verrou:
            return self._en_attente.popitem(last=False) if self._en_attente else None

    def annuler(self, id_appel: str):
        with self._verrou:
            self._en_attente.pop(id_appel, None)


_lanceur = None


def lanceur():
    global _lanceur
    if _lanceur is None:
        _lanceur = LanceurAMI() if reglages.lanceur_sortant == "ami" else LanceurSimulateur()
    return _lanceur


# ------------------------------------------------------------ planificateur
def dans_horaires(client: Client, instant: datetime) -> bool:
    heure = instant.astimezone(ZoneInfo(reglages.fuseau_horaire)).hour
    return client.heure_debut <= heure < client.heure_fin


async def tour(instant: datetime | None = None) -> int:
    """Un passage du planificateur. Renvoie le nombre d'appels lancés."""
    instant = instant or datetime.now(timezone.utc)
    a_lancer: list[tuple[int, str, str]] = []

    with SessionLocale() as db:
        # 1) appels qui sonnent dans le vide depuis trop longtemps
        limite = instant - timedelta(seconds=reglages.delai_sonnerie + 5)
        for appel in db.scalars(select(Appel).where(
                Appel.direction == "sortant", Appel.statut == "en_attente", Appel.debut < limite)):
            appel.statut = "sans_reponse"
            if isinstance(lanceur(), LanceurSimulateur):
                lanceur().annuler(appel.uuid)
            if appel.contact is not None:
                epuise = appel.contact.tentatives >= reglages.max_tentatives
                appel.contact.statut = "echec" if epuise else "sans_reponse"
                if appel.contact.rendez_vous_id:
                    rdv = db.get(RendezVous, appel.contact.rendez_vous_id)
                    if rdv is not None and rdv.rappel_statut in ("prevu", "en_cours"):
                        rdv.rappel_statut = "sans_reponse"
        db.commit()

        # 2) places disponibles
        occupes = db.scalar(select(func.count()).select_from(Appel).where(
            Appel.direction == "sortant", Appel.statut.in_(("en_attente", "en_cours")))) or 0
        libres = reglages.max_appels_sortants_simultanes - occupes
        if libres <= 0:
            return 0

        # 3) prochains contacts à appeler, client par client :
        #    - liste de contacts : seulement si les appels automatiques sont démarrés
        #    - rappels de rendez-vous programmés (la veille) : dès que l'heure est passée
        rappel_avant = instant - timedelta(minutes=reglages.delai_entre_tentatives_minutes)
        clients = db.scalars(select(Client).where(
            Client.actif, Client.mode.in_((APPELS, LES_DEUX))).order_by(Client.id))
        for client in clients:
            if libres <= 0:
                break
            if not dans_horaires(client, instant):
                continue
            types = [Contact.planifie_le <= instant]
            if client.campagne_active:
                types.append(Contact.planifie_le.is_(None))
            contacts = db.scalars(select(Contact).where(
                Contact.client_id == client.id, or_(*types),
                or_(Contact.statut == "a_appeler",
                    and_(Contact.statut == "sans_reponse", Contact.dernier_essai < rappel_avant)),
            ).order_by(Contact.planifie_le.is_(None), Contact.tentatives, Contact.id).limit(libres)).all()
            for contact in contacts:
                appel = Appel(uuid=str(uuid_mod.uuid4()), client_id=client.id, direction="sortant",
                              contact_id=contact.id, numero_appelant=contact.numero, debut=instant)
                contact.statut, contact.dernier_essai = "en_cours", instant
                if contact.rendez_vous_id:
                    rdv = db.get(RendezVous, contact.rendez_vous_id)
                    if rdv is not None and rdv.rappel_statut in ("prevu", "sans_reponse"):
                        rdv.rappel_statut = "en_cours"
                contact.tentatives += 1
                db.add(appel)
                a_lancer.append((appel.id, appel.uuid, contact.numero))
                libres -= 1
        db.commit()

    # 4) composer les numéros (hors transaction)
    for _, id_appel, numero in a_lancer:
        try:
            await lanceur().lancer(id_appel, numero)
            log.info("Appel sortant lancé vers %s (%s)", numero, id_appel)
        except Exception as e:
            log.error("Impossible d'appeler %s : %s", numero, e)
            with SessionLocale() as db:
                appel = db.scalar(select(Appel).where(Appel.uuid == id_appel))
                appel.statut = "sans_reponse"
                if appel.contact is not None:
                    appel.contact.statut = "sans_reponse"
                db.commit()
    return len(a_lancer)


async def boucle_planificateur():
    log.info("Planificateur d'appels sortants démarré (%s)", reglages.lanceur_sortant)
    while True:
        try:
            await tour()
        except Exception:
            log.exception("Erreur du planificateur")
        await asyncio.sleep(reglages.intervalle_planificateur)
