"""Espace client : ses scénarios, ses appels, ses contacts à appeler, ses statistiques."""

from datetime import datetime, timezone

import asyncio
import io
import wave

import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..conversation import (Contexte, prompt_systeme, lire_actions, lire_issue, messages_llm, nettoyer, normaliser_numero, personnaliser,
                            scenario_pour_contact)
from ..database import get_db
from ..models import Appel, Client, Contact
from .. import connaissances, site_web
from ..protection import Limiteur, tickets_appel
from pydantic import BaseModel, Field
from ..agenda import google
from ..agenda import service as agenda
from ..agenda.creneaux import date_orale, lire_jours, lire_plages
from ..models import Connaissance, QuestionSansReponse, RendezVous
from ..schemas import (ConnaissanceCreation, ConnaissanceSortie, PassageTrouve, QuestionSortie, RechercheConnaissance,
                       ReponseQuestion, AgendaModif, AgendaSortie, ApercuVoix, AppelDetail, RendezVousSortie, AppelResume, CampagneModif, ClientSortie, ContactCreation,
                       ContactSortie, ReponseTest, ScenarioModif, Statistiques, TestScenario, Voix)
from ..securite import client_connecte
from ..voix import fabrique

router = APIRouter(prefix="/api/moi", tags=["client"])


def exiger_appels_sortants(client: Client = Depends(client_connecte)) -> Client:
    if not client.appelle:
        raise HTTPException(403, "Les appels sortants ne sont pas activés pour ce compte")
    return client


# ------------------------------------------------------------ compte et scénarios
def _limite(maximum: int, fenetre: float, quoi: str):
    """Limite par client des actions qui coûtent (appels à l'IA, synthèse vocale, lecture de sites) :
    un compte volé ou un script ne peut pas épuiser les quotas gratuits de toute la plateforme."""
    limiteur = Limiteur(maximum, fenetre)

    def verifier(client: Client = Depends(client_connecte)):
        cle = str(client.id)
        if limiteur.atteint(cle):
            raise HTTPException(429, f"Trop de {quoi} en peu de temps. Réessaie dans quelques minutes.")
        limiteur.noter(cle)
    verifier.limiteur = limiteur
    return verifier


LIMITE_TESTS = _limite(40, 300, "messages de test")
LIMITE_VOIX = _limite(30, 300, "écoutes de voix")
LIMITE_IMPORTS = _limite(30, 3600, "imports")


@router.get("", response_model=ClientSortie)
def mon_compte(client: Client = Depends(client_connecte)):
    return client


@router.put("/scenario", response_model=ClientSortie)
def modifier_scenario(donnees: ScenarioModif, client: Client = Depends(client_connecte),
                      db: Session = Depends(get_db)):
    for cle, valeur in donnees.model_dump(exclude_none=True).items():
        setattr(client, cle, valeur)
    db.commit()
    return client


@router.post("/tester", response_model=ReponseTest, dependencies=[Depends(LIMITE_TESTS)])
async def tester_scenario(donnees: TestScenario, client: Client = Depends(client_connecte)):
    """Simule un appel au clavier pour tester un scénario sans téléphone."""
    if donnees.type == "sortant":
        scenario = scenario_pour_contact(client.scenario_sortant, "Karim", "0600000000")
        premiere = personnaliser(client.premiere_phrase_sortante, "Karim")
    else:
        scenario, premiere = client.scenario, client.premiere_phrase
    scenario = prompt_systeme(scenario, Contexte(
        nom_assistante=client.nom_assistante or "Sara", entreprise=client.nom, sortant=donnees.type == "sortant",
        numero_interlocuteur="0600000000", transfert_possible=bool(client.numero_transfert),
        multilingue=bool(client.multilingue)))
    if client.agenda_actif:
        scenario += await asyncio.to_thread(agenda.texte_pour_ia, client.id, "0600000000")
    scenario += await asyncio.to_thread(connaissances.contexte_pour_ia, client.id, donnees.message)
    historique = [("ia", premiere)] + [(m.role, m.texte) for m in donnees.historique]
    historique.append(("appelant", donnees.message))
    try:
        brut = await fabrique.llm().completer(messages_llm(scenario, historique))
    except Exception as e:
        raise HTTPException(503, f"Le moteur d'IA ne répond pas : {e}")
    texte, actions = lire_actions(brut)
    action = None
    for a in actions:
        if (rdv := agenda.lire_action_rdv(a)) is not None:
            action = (f"📅 En vrai appel, ce rendez-vous serait réservé : {date_orale(rdv['debut'])} — "
                      f"{rdv['nom']}, {rdv['telephone']}, {rdv['motif']}")
        elif (issue := lire_issue(a)) is not None:
            action = f"📋 Résultat noté sur la fiche du contact : {issue[0].replace('_', ' ')}" + (
                f" ({issue[1]})" if issue[1] else "")
        elif a.upper().startswith("QUESTION") and ":" in a:
            action = (f"❓ Question non trouvée, transmise à l'équipe : « {a.split(':', 1)[1].strip()} » "
                      "(en vrai appel, elle apparaît dans l'onglet Connaissances)")
    return ReponseTest(reponse=nettoyer(texte), fin=any(a.upper() == "FIN" for a in actions), action=action)


# ------------------------------------------------------------ voix
@router.post("/ticket-appel")
def ticket_appel(client: Client = Depends(client_connecte)):
    """Ticket à usage unique pour tester son assistante en appel vocal depuis son espace."""
    return {"ticket": tickets_appel.creer(client.id)}


@router.get("/voix", response_model=list[Voix])
def voix_disponibles(client: Client = Depends(client_connecte)):
    return [Voix(id=i, nom=n) for i, n in fabrique.voix_disponibles()]


@router.post("/voix/apercu", dependencies=[Depends(LIMITE_VOIX)])
async def apercu_voix(donnees: ApercuVoix, client: Client = Depends(client_connecte)):
    """Fait entendre une voix dans le tableau de bord (fichier WAV)."""
    texte = donnees.texte.strip() or client.premiere_phrase
    try:
        audio, taux = await asyncio.to_thread(fabrique.tts().synthetiser, texte, donnees.voix or None)
    except Exception as e:
        raise HTTPException(503, f"Voix indisponible : {e}")
    tampon = io.BytesIO()
    with wave.open(tampon, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(taux)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return Response(tampon.getvalue(), media_type="audio/wav")


# ------------------------------------------------------------ base de connaissances
@router.get("/connaissances", response_model=list[ConnaissanceSortie])
def mes_connaissances(client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    return db.scalars(select(Connaissance).where(Connaissance.client_id == client.id)
                      .order_by(Connaissance.titre)).all()


@router.post("/connaissances", response_model=ConnaissanceSortie, status_code=201)
def ajouter_connaissance(donnees: ConnaissanceCreation, client: Client = Depends(client_connecte),
                         db: Session = Depends(get_db)):
    fiche = Connaissance(client_id=client.id, titre=donnees.titre.strip(), contenu=donnees.contenu.strip())
    db.add(fiche)
    db.commit()
    connaissances.invalider(client.id)
    return fiche


@router.put("/connaissances/{fiche_id}", response_model=ConnaissanceSortie)
def modifier_connaissance(fiche_id: int, donnees: ConnaissanceCreation, client: Client = Depends(client_connecte),
                          db: Session = Depends(get_db)):
    fiche = db.get(Connaissance, fiche_id)
    if fiche is None or fiche.client_id != client.id:
        raise HTTPException(404, "Fiche introuvable")
    fiche.titre, fiche.contenu = donnees.titre.strip(), donnees.contenu.strip()
    db.commit()
    connaissances.invalider(client.id)
    return fiche


@router.delete("/connaissances/{fiche_id}", status_code=204)
def supprimer_connaissance(fiche_id: int, client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    fiche = db.get(Connaissance, fiche_id)
    if fiche is None or fiche.client_id != client.id:
        raise HTTPException(404, "Fiche introuvable")
    db.delete(fiche)
    db.commit()
    connaissances.invalider(client.id)


@router.post("/connaissances/importer", response_model=ConnaissanceSortie, status_code=201,
             dependencies=[Depends(LIMITE_IMPORTS)])
async def importer_document(fichier: UploadFile = File(...), client: Client = Depends(client_connecte),
                            db: Session = Depends(get_db)):
    """Importe un document (.txt, .md ou .pdf) : il est découpé en passages et devient cherchable."""
    donnees = await fichier.read()
    if len(donnees) > 10 * 1024 * 1024:
        raise HTTPException(400, "Fichier trop gros (10 Mo maximum)")
    nom = (fichier.filename or "document").rsplit("/", 1)[-1]
    try:
        if nom.lower().endswith(".pdf"):
            texte = await asyncio.to_thread(connaissances.extraire_texte_pdf, donnees)
        elif nom.lower().endswith((".txt", ".md", ".csv")):
            texte = donnees.decode("utf-8", errors="replace")
        else:
            raise HTTPException(400, "Format accepté : .txt, .md, .csv ou .pdf")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"Lecture du fichier impossible : {e}")
    if not texte.strip():
        raise HTTPException(400, "Aucun texte trouvé (un PDF scanné en image ne contient pas de texte lisible)")
    fiche = Connaissance(client_id=client.id, titre=nom.rsplit(".", 1)[0][:300], contenu=texte[:200_000],
                         source="fichier")
    db.add(fiche)
    db.commit()
    connaissances.invalider(client.id)
    return fiche


class ImportSite(BaseModel):
    url: str = Field(min_length=4, max_length=500)


@router.post("/connaissances/importer-site", response_model=list[ConnaissanceSortie], status_code=201,
             dependencies=[Depends(LIMITE_IMPORTS)])
async def importer_site(donnees: ImportSite, client: Client = Depends(client_connecte),
                        db: Session = Depends(get_db)):
    """L'assistante lit le site de l'entreprise : chaque page utile devient une fiche."""
    try:
        pages = await asyncio.to_thread(site_web.explorer, donnees.url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not pages:
        raise HTTPException(400, "Aucune page lisible trouvée sur ce site (site inaccessible ou fait uniquement d'images)")
    fiches = []
    for page in pages:
        # si la page a déjà été importée, on la met à jour au lieu de la dupliquer
        fiche = db.scalar(select(Connaissance).where(Connaissance.client_id == client.id,
                                                     Connaissance.source == "site",
                                                     Connaissance.titre == page.titre[:300]))
        if fiche is None:
            fiche = Connaissance(client_id=client.id, titre=page.titre[:300], source="site")
            db.add(fiche)
        fiche.contenu = f"{page.texte[:50_000]}\n\n(Source : {page.url})"
        fiches.append(fiche)
    db.commit()
    connaissances.invalider(client.id)
    return fiches


@router.post("/connaissances/chercher", response_model=list[PassageTrouve])
def tester_recherche(donnees: RechercheConnaissance, client: Client = Depends(client_connecte)):
    """Montre ce que l'IA trouverait pour une question (utile pour vérifier sa base)."""
    return [PassageTrouve(**r.__dict__) for r in connaissances.chercher(client.id, donnees.question)]


@router.get("/questions", response_model=list[QuestionSortie])
def questions_sans_reponse(client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    return db.scalars(select(QuestionSansReponse).where(
        QuestionSansReponse.client_id == client.id, QuestionSansReponse.statut == "ouverte")
        .order_by(QuestionSansReponse.cree_le.desc())).all()


@router.post("/questions/{question_id}/repondre", response_model=ConnaissanceSortie, status_code=201)
def repondre_question(question_id: int, donnees: ReponseQuestion, client: Client = Depends(client_connecte),
                      db: Session = Depends(get_db)):
    """La réponse devient une fiche : l'IA saura répondre la prochaine fois."""
    q = db.get(QuestionSansReponse, question_id)
    if q is None or q.client_id != client.id:
        raise HTTPException(404, "Question introuvable")
    fiche = Connaissance(client_id=client.id, titre=q.question[:300], contenu=donnees.reponse.strip(), source="question")
    q.statut = "traitee"
    db.add(fiche)
    db.commit()
    connaissances.invalider(client.id)
    return fiche


@router.post("/questions/{question_id}/ignorer", status_code=204)
def ignorer_question(question_id: int, client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    q = db.get(QuestionSansReponse, question_id)
    if q is None or q.client_id != client.id:
        raise HTTPException(404, "Question introuvable")
    q.statut = "ignoree"
    db.commit()


# ------------------------------------------------------------ agenda et rendez-vous
def _agenda(client: Client) -> AgendaSortie:
    try:
        prochains = [date_orale(d) for d in agenda.creneaux(client.id)[:5]] if client.agenda_actif else []
    except Exception:
        prochains = []
    return AgendaSortie(
        agenda_actif=client.agenda_actif, rdv_duree=client.rdv_duree, jours_ouverts=client.jours_ouverts,
        plages_horaires=client.plages_horaires, rappel_veille=client.rappel_veille,
        google_agenda_id=client.google_agenda_id or "", google_configure=google.configure(),
        compte_service=google.email_compte_service(), prochains_creneaux=prochains)


@router.get("/agenda", response_model=AgendaSortie)
def mon_agenda(client: Client = Depends(client_connecte)):
    return _agenda(client)


@router.put("/agenda", response_model=AgendaSortie)
def modifier_agenda(donnees: AgendaModif, client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    champs = donnees.model_dump(exclude_none=True)
    if "plages_horaires" in champs and not lire_plages(champs["plages_horaires"]):
        raise HTTPException(400, "Horaires invalides. Exemple : 09:00-13:00, 15:00-19:00")
    if "jours_ouverts" in champs and not lire_jours(champs["jours_ouverts"]):
        raise HTTPException(400, "Coche au moins un jour d'ouverture")
    if "google_agenda_id" in champs:
        champs["google_agenda_id"] = champs["google_agenda_id"].strip()
    for cle, valeur in champs.items():
        setattr(client, cle, valeur)
    db.commit()
    return _agenda(client)


@router.post("/agenda/tester-google")
async def tester_google(client: Client = Depends(client_connecte)):
    if not google.configure():
        raise HTTPException(400, "Google Agenda n'est pas encore configuré sur la plateforme (voir le README).")
    if not client.google_agenda_id:
        raise HTTPException(400, "Indique d'abord l'identifiant de ton agenda.")
    try:
        nom = await asyncio.to_thread(google.tester, client.google_agenda_id)
    except Exception as e:
        raise HTTPException(400, "Accès refusé. Vérifie que l'agenda est bien partagé avec "
                                 f"{google.email_compte_service()} (droit « modifier les événements »). Détail : {e}")
    return {"message": f"Connexion réussie à l'agenda « {nom} »."}


@router.get("/rendez-vous", response_model=list[RendezVousSortie])
def mes_rendez_vous(passes: bool = False, client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    requete = select(RendezVous).where(RendezVous.client_id == client.id)
    if not passes:
        requete = requete.where(RendezVous.fin >= datetime.now(timezone.utc))
    return db.scalars(requete.order_by(RendezVous.debut).limit(300)).all()


@router.post("/rendez-vous/{rdv_id}/annuler", response_model=RendezVousSortie)
async def annuler_rendez_vous(rdv_id: int, client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    rdv = db.get(RendezVous, rdv_id)
    if rdv is None or rdv.client_id != client.id:
        raise HTTPException(404, "Rendez-vous introuvable")
    resultat = await asyncio.to_thread(agenda.annuler, rdv_id)
    if not resultat.ok:
        raise HTTPException(409, resultat.message)
    db.expire_all()
    return db.get(RendezVous, rdv_id)


# ------------------------------------------------------------ historique des appels
@router.get("/appels", response_model=list[AppelResume])
def mes_appels(limite: int = 100, client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    return db.scalars(
        select(Appel).where(Appel.client_id == client.id, Appel.statut != "en_attente")
        .order_by(Appel.debut.desc()).limit(min(limite, 500))
    ).all()


@router.get("/appels/{appel_id}", response_model=AppelDetail)
def detail_appel(appel_id: int, client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    appel = db.get(Appel, appel_id)
    if appel is None or appel.client_id != client.id:
        raise HTTPException(404, "Appel introuvable")
    return appel


@router.get("/statistiques", response_model=Statistiques)
def statistiques(client: Client = Depends(client_connecte), db: Session = Depends(get_db)):
    def compter(*conditions):
        return db.scalar(select(func.count()).select_from(Appel).where(
            Appel.client_id == client.id, Appel.statut == "termine", *conditions)) or 0

    secondes = db.scalar(select(func.coalesce(func.sum(Appel.duree_secondes), 0))
                         .where(Appel.client_id == client.id, Appel.statut == "termine")) or 0
    debut_jour = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    restants = db.scalar(select(func.count()).select_from(Contact).where(
        Contact.client_id == client.id, Contact.statut.in_(("a_appeler", "sans_reponse", "en_cours")))) or 0
    return Statistiques(
        nombre_appels=compter(), appels_recus=compter(Appel.direction == "entrant"),
        appels_emis=compter(Appel.direction == "sortant"), minutes_totales=round(secondes / 60, 1),
        appels_aujourdhui=compter(Appel.debut >= debut_jour), contacts_restants=restants)


# ------------------------------------------------------------ appels sortants
@router.get("/contacts", response_model=list[ContactSortie])
def mes_contacts(client: Client = Depends(exiger_appels_sortants), db: Session = Depends(get_db)):
    # d'abord ceux qui restent à appeler, puis les plus récents
    a_faire = case((Contact.statut.in_(("a_appeler", "en_cours", "sans_reponse")), 0), else_=1)
    return db.scalars(select(Contact).where(Contact.client_id == client.id)
                      .order_by(a_faire, Contact.dernier_essai.desc().nulls_last(), Contact.id.desc())).all()


@router.post("/contacts", response_model=list[ContactSortie], status_code=201)
def ajouter_contacts(contacts: list[ContactCreation], client: Client = Depends(exiger_appels_sortants),
                     db: Session = Depends(get_db)):
    """Ajoute un ou plusieurs contacts (ex. une liste collée depuis Excel)."""
    if len(contacts) > 5000:
        raise HTTPException(400, "5000 contacts maximum par envoi")
    nouveaux = []
    for c in contacts:
        numero = normaliser_numero(c.numero)
        if numero:
            nouveaux.append(Contact(client_id=client.id, nom=c.nom.strip(), numero=numero, details=c.details.strip()))
    if not nouveaux:
        raise HTTPException(400, "Aucun numéro valide")
    db.add_all(nouveaux)
    db.commit()
    return nouveaux


@router.delete("/contacts/{contact_id}", status_code=204)
def supprimer_contact(contact_id: int, client: Client = Depends(exiger_appels_sortants),
                      db: Session = Depends(get_db)):
    contact = db.get(Contact, contact_id)
    if contact is None or contact.client_id != client.id:
        raise HTTPException(404, "Contact introuvable")
    if contact.statut == "en_cours":
        raise HTTPException(409, "Ce contact est en cours d'appel")
    db.delete(contact)
    db.commit()


@router.post("/contacts/{contact_id}/rappeler", response_model=ContactSortie)
def rappeler(contact_id: int, client: Client = Depends(exiger_appels_sortants), db: Session = Depends(get_db)):
    contact = db.get(Contact, contact_id)
    if contact is None or contact.client_id != client.id:
        raise HTTPException(404, "Contact introuvable")
    if contact.statut != "en_cours":
        contact.statut, contact.tentatives = "a_appeler", 0
        db.commit()
    return contact


@router.put("/campagne", response_model=ClientSortie)
def modifier_campagne(donnees: CampagneModif, client: Client = Depends(exiger_appels_sortants),
                      db: Session = Depends(get_db)):
    """Démarre / met en pause les appels sortants et règle les horaires."""
    if donnees.active is not None:
        client.campagne_active = donnees.active
    if donnees.heure_debut is not None:
        client.heure_debut = donnees.heure_debut
    if donnees.heure_fin is not None:
        client.heure_fin = donnees.heure_fin
    if client.heure_debut >= client.heure_fin:
        db.rollback()
        raise HTTPException(400, "L'heure de début doit être avant l'heure de fin")
    db.commit()
    return client
