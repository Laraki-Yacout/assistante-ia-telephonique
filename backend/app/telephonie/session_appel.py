"""Déroulement d'un appel, du décroché au raccroché — par téléphone ou depuis le navigateur.

écoute -> détection de fin de phrase -> STT -> LLM -> TTS -> envoi

La « connexion » (Asterisk/AudioSocket ou navigateur/WebSocket) fournit :
  taux                      fréquence de l'audio (8000 au téléphone, 16000 dans le navigateur)
  lire()                    -> (type, contenu)
  envoyer_audio(pcm, arret) envoie de l'audio en temps réel
  notifier(evenement)       informe l'interface (texte en direct, arrêt de la voix...) — facultatif
  raccrocher(), fermer()
"""

import asyncio
import logging
import time
from collections import deque

import numpy as np
from sqlalchemy import select

from ..config import reglages
from .. import connaissances, notifications
from ..agenda import service as agenda
from ..conversation import (SCENARIO_RAPPEL, Contexte, analyser_appel, prompt_systeme, en_phrases, extraire_actions, generer_resume, messages_llm, nettoyer,
                            personnaliser, scenario_pour_contact)
from ..database import SessionLocale
from ..models import Appel, Contact, Message, QuestionSansReponse, maintenant
from ..voix import fabrique
from .. import langues
from ..conversation import lire_issue
from collections import Counter
from .audio import TAUX_TELEPHONE, DetecteurParole, float_vers_pcm16, pcm16_vers_float, reechantillonner
from .audiosocket import AUDIO, ERREUR, IDENTIFIANT, RACCROCHER, ConnexionAudio, lire_uuid

log = logging.getLogger("appels")
PHRASE_ERREUR = "Excusez-moi, je n'ai pas bien compris. Pouvez-vous répéter ?"
# Phrases dites sans passer par l'IA (instantané), variées pour ne pas sonner comme un robot
PHRASES_PAS_ENTENDU = ["Pardon, je n'ai pas bien entendu. Vous pouvez répéter ?",
                       "Excusez-moi, la ligne a coupé un instant. Vous disiez ?"]
PHRASE_RELANCE = "Allô ? Vous êtes toujours là ?"
PHRASE_SILENCE_FIN = "Je n'entends plus rien, je vais raccrocher. N'hésitez pas à rappeler. Bonne journée !"


async def gerer_connexion(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    """Point d'entrée téléphone : Asterisk vient d'ouvrir une connexion AudioSocket."""
    conn = ConnexionAudio(reader, writer)
    try:
        type_, contenu = await asyncio.wait_for(conn.lire(), timeout=5)
        if type_ != IDENTIFIANT:
            raise ValueError("premier message inattendu")
        uuid = lire_uuid(contenu)
    except Exception as e:
        log.warning("Connexion refusée : %s", e)
        await conn.fermer()
        return
    await demarrer_session(uuid, conn)


async def demarrer_session(uuid: str, conn, interruption: bool | None = None, duree_max: int | None = None,
                           nom_interlocuteur: str = ""):
    """Retrouve l'appel préparé (UUID), choisit le bon scénario et déroule la conversation."""
    with SessionLocale() as db:
        appel = db.scalar(select(Appel).where(Appel.uuid == uuid))
        if appel is None or appel.statut != "en_attente" or not appel.client.actif:
            log.warning("Appel inconnu ou déjà traité : %s", uuid)
            await conn.raccrocher()
            return
        appel.statut, appel.debut = "en_cours", maintenant()
        client, contact = appel.client, appel.contact
        if appel.direction == "sortant":
            # l'IA appelle : scénario sortant, personnalisé avec le nom de la personne
            nom = contact.nom if contact else nom_interlocuteur
            numero = contact.numero if contact else (appel.numero_appelant or "")
            if contact is not None and contact.planifie_le is not None:
                # rappel automatique d'un rendez-vous, la veille
                scenario = scenario_pour_contact(SCENARIO_RAPPEL.format(entreprise=client.nom), nom, numero,
                                                 contact.details)
                premiere = (f"Bonjour, je suis bien avec {nom} ? Ici l'assistante de {client.nom}, "
                            "je vous appelle au sujet de votre rendez-vous.")
            else:
                scenario = scenario_pour_contact(client.scenario_sortant, nom, numero,
                                                 contact.details if contact else "")
                premiere = personnaliser(client.premiere_phrase_sortante, nom)
            numero_interlocuteur = numero
        else:
            scenario, premiere = client.scenario, client.premiere_phrase
            numero_interlocuteur = appel.numero_appelant or ""
        db.commit()
        scenario = prompt_systeme(scenario, Contexte(
            nom_assistante=client.nom_assistante or "Sara", entreprise=client.nom,
            sortant=appel.direction == "sortant", numero_interlocuteur=numero_interlocuteur,
            transfert_possible=bool(client.numero_transfert), multilingue=bool(client.multilingue)))
        if getattr(conn, "attend_resume", False):
            source = "navigateur"
        elif contact is not None and contact.planifie_le is not None:
            source = "rappel"
        else:
            source = "appel_emis" if appel.direction == "sortant" else "appel_recu"
        options = dict(contact_id=appel.contact_id, source=source, client_id=client.id, vocabulaire=client.vocabulaire, voix=client.voix or None,
                       interruption=interruption, duree_max=duree_max,
                       agenda_client_id=client.id if client.agenda_actif else None,
                       rdv_lie_id=contact.rendez_vous_id if contact else None,
                       numero_interlocuteur=numero_interlocuteur, multilingue=bool(client.multilingue))
        appel_id, direction, client_id = appel.id, appel.direction, appel.client_id

    session = SessionAppel(conn, appel_id, scenario, premiere, **options)
    await session.preparer_agenda()

    log.info("Appel %s %s commencé (client %s)", direction, uuid, client_id)
    await session.executer()
    log.info("Appel %s terminé", uuid)



MAX_RESERVATIONS_PAR_APPEL = 3
MAX_QUESTIONS_PAR_APPEL = 5

class SessionAppel:
    def __init__(self, conn, appel_id: int, scenario: str, premiere_phrase: str,
                 contact_id: int | None = None, vocabulaire: str = "", voix: str | None = None,
                 interruption: bool | None = None, duree_max: int | None = None,
                 agenda_client_id: int | None = None, rdv_lie_id: int | None = None, numero_interlocuteur: str = "",
                 source: str = "appel_recu", client_id: int | None = None, multilingue: bool = False):
        self.conn = conn
        self.multilingue = multilingue
        self.langue = "fr"                       # langue actuelle de la personne
        self.langues_entendues: Counter = Counter()
        self.issue: tuple[str, str] | None = None   # résultat d'un appel sortant (commande confirmée...)
        self.client_id = client_id
        self.source = source
        self.a_reserve = False
        # garde-fous si un appelant manipule l'IA par la parole : nombre d'actions limité par appel
        self.nb_reservations = 0
        self.nb_questions = 0
        self.transfert: str | None = None        # numéro vers lequel transférer l'appel
        self.agenda_client_id = agenda_client_id
        self.rdv_lie_id = rdv_lie_id
        self.numero_interlocuteur = numero_interlocuteur
        self.taux = getattr(conn, "taux", TAUX_TELEPHONE)
        self.vocabulaire = vocabulaire
        self.voix = voix
        self.interruption = reglages.interruption if interruption is None else interruption
        self.duree_max = duree_max or reglages.duree_max_appel
        self.appel_id = appel_id
        self.contact_id = contact_id
        self.scenario_base = self.scenario = scenario
        self.premiere_phrase = premiere_phrase
        self.historique: list[tuple[str, str]] = []
        self.entrant: asyncio.Queue = asyncio.Queue()
        self.raccroche = asyncio.Event()
        self.ia_parle = False
        self.coupure = asyncio.Event()     # l'IA doit se taire (raccroché ou interrompue)
        self.interrompu = False
        self.stt, self.llm, self.tts = fabrique.stt(), fabrique.llm(), fabrique.tts()

    async def preparer_agenda(self):
        """Ajoute au scénario les créneaux libres (si la prise de rendez-vous est activée)."""
        if self.agenda_client_id is None:
            return
        try:
            texte = await asyncio.to_thread(agenda.texte_pour_ia, self.agenda_client_id, self.numero_interlocuteur)
            self.scenario = self.scenario_base + texte
        except Exception:
            log.exception("Agenda indisponible pour l'appel %s", self.appel_id)

    def _notifier(self, evenement: dict):
        """Envoie une information à l'interface (navigateur). Sans effet au téléphone."""
        if hasattr(self.conn, "notifier"):
            asyncio.get_running_loop().create_task(self.conn.notifier(evenement))

    # ------------------------------------------------------------ cycle de l'appel
    async def executer(self):
        depart = time.monotonic()
        lecteur = asyncio.create_task(self._lire_entree())
        try:
            await asyncio.wait_for(self._conversation(), timeout=self.duree_max)
        except asyncio.TimeoutError:
            log.info("Durée maximale atteinte pour l'appel %s", self.appel_id)
        except Exception:
            log.exception("Erreur pendant l'appel %s", self.appel_id)
        finally:
            lecteur.cancel()
            duree = int(time.monotonic() - depart)
            if getattr(self.conn, "attend_resume", False):
                # navigateur : on montre le résumé avant de « raccrocher »
                self._notifier({"type": "analyse"})
                await self._terminer(duree)
                await self.conn.raccrocher()
            elif self.transfert:
                # téléphone : on ferme l'audio sans raccrocher ; Asterisk enchaîne sur le transfert
                await self.conn.fermer()
                await self._terminer(duree)
            else:
                # téléphone : on libère la ligne tout de suite
                await self.conn.raccrocher()
                await self._terminer(duree)

    async def _conversation(self):
        self._noter("ia", self.premiere_phrase)
        await self._parler(self._une_phrase(self.premiere_phrase))

        detecteur = DetecteurParole(silence_fin=reglages.silence_fin, duree_max=reglages.duree_max_parole,
                                    taux=self.taux)
        boucle = asyncio.get_running_loop()
        derniere_activite, relances, incompris = boucle.time(), 0, 0
        while not self.raccroche.is_set():
            try:
                trame = await asyncio.wait_for(self.entrant.get(), timeout=1.0)
            except asyncio.TimeoutError:
                trame = b""                       # pas d'audio reçu : on vérifie quand même le silence
            if trame is None:
                return
            audio = detecteur.ajouter(pcm16_vers_float(trame)) if trame else None
            if detecteur.parle:
                derniere_activite, relances = boucle.time(), 0

            # la personne ne dit plus rien : on relance une fois, puis on raccroche poliment
            if audio is None:
                if not detecteur.parle and boucle.time() - derniere_activite > reglages.silence_relance:
                    if relances == 0:
                        await self._dire(langues.phrase("relance", self.langue))
                        relances, derniere_activite = 1, boucle.time()
                    else:
                        await self._dire(langues.phrase("silence_fin", self.langue))
                        return
                continue

            self._notifier({"type": "reflexion"})
            texte = await self._transcrire(reechantillonner(audio, self.taux, 16000))
            if not texte:
                # du son, mais rien de compréhensible : on demande de répéter (2 fois au maximum)
                if len(audio) / self.taux >= 1.0 and incompris < 2:
                    await self._dire(langues.phrase("pas_entendu", self.langue, incompris))
                    incompris += 1
                else:
                    self._notifier({"type": "ecoute"})
                derniere_activite = boucle.time()
                continue
            incompris = 0
            self._noter("appelant", texte)

            fin = await self._repondre()
            detecteur.reinitialiser()
            derniere_activite = boucle.time()
            if fin or self.transfert:
                return

    async def _transcrire(self, audio_16k) -> str:
        """Voix -> texte. En mode multilingue, détecte aussi la langue de la personne."""
        if self.multilingue and hasattr(self.stt, "transcrire_langue"):
            texte, langue = await asyncio.to_thread(self.stt.transcrire_langue, audio_16k, self.vocabulaire)
            if texte and langue:
                if langue != self.langue:
                    log.info("Appel %s : la personne parle maintenant en %s", self.appel_id, langue)
                    self._notifier({"type": "note", "texte": "Langue : " + langues.NOMS_LANGUES[langue]})
                self.langue = langue
                self.langues_entendues[langue] += 1
            return texte
        return await asyncio.to_thread(self.stt.transcrire, audio_16k, self.vocabulaire)

    async def _dire(self, phrase: str):
        """Phrase toute faite, dite immédiatement (sans passer par l'IA)."""
        self._noter("ia", phrase)
        await self._parler(self._une_phrase(phrase))

    async def _repondre(self, essai: int = 0) -> bool:
        """Fait répondre l'IA, puis exécute ses actions (fin d'appel, rendez-vous...).
        Renvoie True si elle a terminé l'appel."""
        dit, actions = [], []

        # base de connaissances : les passages utiles pour la dernière question
        derniere = next((t for r, t in reversed(self.historique) if r == "appelant"), "")
        extraits = ""
        if self.client_id is not None:
            try:
                extraits = await asyncio.to_thread(connaissances.contexte_pour_ia, self.client_id, derniere)
            except Exception:
                log.exception("Recherche dans la base de connaissances impossible")
        instructions = self.scenario + extraits

        async def phrases():
            flux = extraire_actions(self.llm.flux(messages_llm(instructions, self.historique)), actions)
            async for phrase in en_phrases(flux):
                propre = nettoyer(phrase)
                if propre:
                    dit.append(propre)
                    # texte affiché en direct, phrase par phrase
                    self._notifier({"type": "texte", "role": "ia", "texte": propre, "suite": len(dit) > 1})
                    yield propre

        try:
            await self._parler(phrases())
        except Exception:
            log.exception("Le moteur d'IA a échoué")
            if not dit:
                erreur = langues.phrase("erreur", self.langue)
                self._notifier({"type": "texte", "role": "ia", "texte": erreur})
                await self._parler(self._une_phrase(erreur))
                dit.append(erreur)
        if dit:
            self._noter("ia", " ".join(dit) + (" […]" if self.interrompu else ""), notifier=False)
        fin = any(a.strip().upper() == "FIN" for a in actions)
        self._noter_questions(actions)
        for action in actions:
            if (issue := lire_issue(action)) is not None:
                self.issue = issue
                self._notifier({"type": "note", "texte": "Résultat noté : " + issue[0].replace("_", " ")})
        if any(a.strip().upper() == "TRANSFERT" for a in actions):
            await self._transferer()
        if await self._executer_actions(actions) and essai == 0 and not self.raccroche.is_set():
            return await self._repondre(essai=1)   # une réservation a échoué : l'IA rebondit
        return fin and not self.interrompu

    async def _transferer(self):
        """L'IA passe la main à un humain de l'équipe."""
        with SessionLocale() as db:
            appel = db.get(Appel, self.appel_id)
            numero = appel.client.numero_transfert if appel else ""
            if not numero:
                return
            appel.transfert_vers = numero
            db.commit()
        self.transfert = numero
        self.historique.append(("systeme", "Appel transféré à un membre de l'équipe."))
        self._notifier({"type": "note", "texte": "Transfert vers un membre de l'équipe"
                        + (" (simulé dans la démo)" if getattr(self.conn, "attend_resume", False) else "")})
        log.info("Appel %s transféré vers %s", self.appel_id, numero)

    def _noter_questions(self, actions: list[str]):
        """Questions auxquelles l'IA n'a pas su répondre : le client les verra dans son tableau de bord."""
        for action in actions:
            if action.strip().upper().startswith("QUESTION") and self.client_id is not None:
                question = action.split(":", 1)[1].strip() if ":" in action else ""
                if question and self.nb_questions < MAX_QUESTIONS_PAR_APPEL:
                    self.nb_questions += 1
                    with SessionLocale() as db:
                        db.add(QuestionSansReponse(client_id=self.client_id, appel_id=self.appel_id,
                                                   question=question[:1000]))
                        db.commit()
                    self._notifier({"type": "note", "texte": "Question transmise à l'équipe"})

    async def _executer_actions(self, actions: list[str]) -> bool:
        """Réservations et annulations demandées par l'IA. Renvoie True si l'IA doit corriger le tir."""
        if self.agenda_client_id is None and self.rdv_lie_id is None:
            return False
        a_corriger, agenda_modifie = False, False
        # les réservations d'abord : on sait ainsi si une annulation est en fait un déplacement
        actions = sorted(actions, key=lambda a: a.strip().upper() == "ANNULER_RDV")
        for action in actions:
            code = action.strip().upper()
            if code == "CONFIRME_RDV" and self.rdv_lie_id:
                res = await asyncio.to_thread(agenda.confirmer, self.rdv_lie_id)
            elif code == "ANNULER_RDV" and self.rdv_lie_id:
                res = await asyncio.to_thread(agenda.annuler, self.rdv_lie_id, "client", self.a_reserve)
            elif self.agenda_client_id and (rdv := agenda.lire_action_rdv(action)) is not None:
                if self.nb_reservations >= MAX_RESERVATIONS_PAR_APPEL:
                    log.warning("Appel %s : trop de réservations demandées, ignorée", self.appel_id)
                    self.historique.append(("systeme", "Limite atteinte : une seule personne ne peut pas réserver "
                                                       "plus de rendez-vous pendant cet appel. Dis-le poliment."))
                    a_corriger = True
                    continue
                self.nb_reservations += 1
                res = await asyncio.to_thread(agenda.reserver, self.agenda_client_id, rdv["debut"], rdv["nom"],
                                              rdv["telephone"], rdv["motif"], self.appel_id, self.source)
                self.a_reserve = self.a_reserve or res.ok
            else:
                continue
            agenda_modifie = True
            self._notifier({"type": "rdv", "ok": res.ok, "message": res.message})
            if res.ok:
                self.historique.append(("systeme", res.message))
            else:
                a_corriger = True
                self.historique.append(("systeme", f"La réservation a échoué : {res.message} Excuse-toi "
                                                   "et propose d'autres créneaux libres de la liste."))
        if agenda_modifie and self.agenda_client_id:
            await self.preparer_agenda()          # la liste des créneaux libres change
        return a_corriger

    # ------------------------------------------------------------ audio
    async def _lire_entree(self):
        """Lit en continu l'audio de l'interlocuteur.
        Pendant que l'IA parle, on surveille si la personne lui coupe la parole :
        si elle parle assez fort et assez longtemps, l'IA se tait et l'écoute."""
        recent: deque = deque()
        duree_recent = duree_voix = 0.0
        try:
            while True:
                type_, contenu = await self.conn.lire()
                if type_ in (RACCROCHER, ERREUR):
                    break
                if type_ != AUDIO or not contenu:
                    continue
                if not self.ia_parle:
                    self.entrant.put_nowait(contenu)
                    recent.clear()
                    duree_recent = duree_voix = 0.0
                    continue
                if not self.interruption:
                    continue
                d = len(contenu) / 2 / self.taux
                recent.append(contenu)
                duree_recent += d
                while duree_recent > 1.0:                    # garde la dernière seconde
                    duree_recent -= len(recent.popleft()) / 2 / self.taux
                trame = pcm16_vers_float(contenu)
                volume = float(np.sqrt(np.mean(trame ** 2)))
                duree_voix = duree_voix + d if volume > reglages.interruption_seuil else max(0.0, duree_voix - d / 2)
                if duree_voix >= reglages.interruption_duree:
                    log.info("L'interlocuteur coupe la parole à l'IA (appel %s)", self.appel_id)
                    self.interrompu, self.ia_parle = True, False
                    self.coupure.set()
                    self._notifier({"type": "stop"})
                    for t in recent:            # on garde le début de sa phrase
                        self.entrant.put_nowait(t)
                    recent.clear()
                    duree_recent = duree_voix = 0.0
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.raccroche.set()
            self.coupure.set()
            self.entrant.put_nowait(None)

    @staticmethod
    async def _une_phrase(texte):
        yield texte

    async def _parler(self, phrases):
        """Transforme les phrases en voix et les envoie. La phrase suivante est
        synthétisée pendant que la précédente est jouée (moins d'attente)."""
        file_audio: asyncio.Queue = asyncio.Queue(maxsize=3)

        coupure = self.coupure = asyncio.Event()
        if self.raccroche.is_set():
            coupure.set()
        self.interrompu = False

        async def produire():
            try:
                async for phrase in phrases:
                    if coupure.is_set():
                        break
                    voix = (langues.voix_pour(langues.langue_du_texte(phrase, self.langue), self.voix)
                            if self.multilingue else self.voix)
                    audio, taux = await asyncio.to_thread(self.tts.synthetiser, phrase, voix)
                    await file_audio.put(float_vers_pcm16(reechantillonner(audio, taux, self.taux)))
            finally:
                if hasattr(phrases, "aclose"):
                    await phrases.aclose()
                await file_audio.put(None)

        async def envoyer():
            premiere = True
            while (pcm := await file_audio.get()) is not None:
                if premiere:
                    self._notifier({"type": "parle"})
                    premiere = False
                await self.conn.envoyer_audio(pcm, coupure)

        self.ia_parle = True
        try:
            await asyncio.gather(produire(), envoyer())
        finally:
            self.ia_parle = False
            if not self.interrompu:
                self._vider_entrant()   # on jette l'écho de la voix de l'IA
            self._notifier({"type": "ecoute"})

    def _vider_entrant(self):
        fin = False
        while not self.entrant.empty():
            fin = fin or self.entrant.get_nowait() is None
        if fin:
            self.entrant.put_nowait(None)

    # ------------------------------------------------------------ base de données
    def _noter(self, role: str, texte: str, notifier: bool = True):
        self.historique.append((role, texte))
        if notifier:
            self._notifier({"type": "texte", "role": role, "texte": texte})
        with SessionLocale() as db:
            db.add(Message(appel_id=self.appel_id, role=role, texte=texte))
            db.commit()

    async def _terminer(self, duree: int):
        analyse = {"resume": None, "motif": None, "sentiment": None, "resultat": None}
        if any(role == "appelant" for role, _ in self.historique):
            try:
                analyse = await analyser_appel(self.llm, self.historique)
            except Exception:
                log.exception("Résumé impossible pour l'appel %s", self.appel_id)
        else:
            analyse["resultat"] = "sans_suite"
        # les faits l'emportent sur l'avis de l'IA
        if self.transfert:
            analyse["resultat"] = "transfere"
        elif self.a_reserve:
            analyse["resultat"] = "rdv_pris"
        resume = analyse["resume"]
        with SessionLocale() as db:
            appel = db.get(Appel, self.appel_id)
            appel.statut, appel.fin, appel.duree_secondes = "termine", maintenant(), duree
            appel.resume = resume
            appel.motif, appel.sentiment, appel.resultat = analyse["motif"], analyse["sentiment"], analyse["resultat"]
            appel.langue = self.langues_entendues.most_common(1)[0][0] if self.langues_entendues else "fr"
            if self.contact_id is not None:
                contact = db.get(Contact, self.contact_id)
                if contact is not None:
                    contact.statut = "termine"
                    if self.issue:
                        contact.issue, contact.issue_detail = self.issue
            db.commit()
        # rappel de la veille : la personne a été jointe, même sans confirmation claire
        agenda.maj_rappel(self.rdv_lie_id, "joint", seulement_si=("prevu", "en_cours", "sans_reponse"))
        if hasattr(self.conn, "notifier"):
            await self.conn.notifier({"type": "resume", "texte": resume or "", "duree": duree})
        # résumé envoyé au client par e-mail / Telegram (en arrière-plan, sans bloquer)
        asyncio.get_running_loop().run_in_executor(None, notifications.notifier_fin_appel, self.appel_id)
