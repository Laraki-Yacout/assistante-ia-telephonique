"""Formats des données échangées avec le tableau de bord (API JSON)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Mode = Literal["reception", "appels", "les_deux"]


class Connexion(BaseModel):
    email: str = Field(max_length=254)
    mot_de_passe: str = Field(max_length=200)


class Jeton(BaseModel):
    token: str
    role: str  # "admin" ou "client"


class ClientCreation(BaseModel):
    nom: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    mot_de_passe: str = Field(min_length=8, max_length=72)     # bcrypt ne lit que 72 octets
    numero_telephone: str | None = None
    mode: Mode = "reception"


Secteur = Literal["sante", "ecommerce", "restaurant", "immobilier", "beaute", "auto", "autre"]


class ClientModif(BaseModel):
    nom: str | None = None
    numero_telephone: str | None = None
    mode: Mode | None = None
    actif: bool | None = None
    mot_de_passe: str | None = Field(default=None, min_length=8, max_length=72)
    scenario: str | None = None
    premiere_phrase: str | None = None
    scenario_sortant: str | None = None
    premiere_phrase_sortante: str | None = None
    vocabulaire: str | None = None
    voix: str | None = None
    demo_publique: bool | None = None
    nom_assistante: str | None = Field(default=None, max_length=60)
    numero_transfert: str | None = Field(default=None, max_length=30)
    multilingue: bool | None = None
    secteur: Secteur | None = None


class ClientSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nom: str
    email: str
    numero_telephone: str | None
    mode: str
    actif: bool
    cree_le: datetime
    scenario: str
    premiere_phrase: str
    scenario_sortant: str
    premiere_phrase_sortante: str
    campagne_active: bool
    heure_debut: int
    heure_fin: int
    vocabulaire: str
    voix: str
    demo_publique: bool
    nom_assistante: str
    numero_transfert: str
    multilingue: bool = False
    secteur: str = "autre"


class ScenarioModif(BaseModel):
    scenario: str | None = Field(default=None, min_length=10, max_length=20_000)
    premiere_phrase: str | None = Field(default=None, min_length=2, max_length=500)
    scenario_sortant: str | None = Field(default=None, min_length=10, max_length=20_000)
    premiere_phrase_sortante: str | None = Field(default=None, min_length=2, max_length=500)
    vocabulaire: str | None = Field(default=None, max_length=2000)
    voix: str | None = Field(default=None, max_length=100)
    nom_assistante: str | None = Field(default=None, min_length=1, max_length=60)
    multilingue: bool | None = None


class CampagneModif(BaseModel):
    active: bool | None = None
    heure_debut: int | None = Field(default=None, ge=0, le=23)
    heure_fin: int | None = Field(default=None, ge=1, le=24)


class ContactCreation(BaseModel):
    nom: str = Field(default="", max_length=120)
    numero: str = Field(max_length=30)
    details: str = Field(default="", max_length=2000)


class ContactSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nom: str
    numero: str
    statut: str
    tentatives: int
    dernier_essai: datetime | None
    planifie_le: datetime | None
    details: str
    issue: str | None = None
    issue_detail: str = ""


class ClientDemo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nom: str
    mode: str
    nom_assistante: str
    multilingue: bool = False
    secteur: str = "autre"


class Voix(BaseModel):
    id: str
    nom: str


class ApercuVoix(BaseModel):
    voix: str | None = None
    texte: str = Field(default="", max_length=300)


class MessageChat(BaseModel):
    role: str  # "ia" ou "appelant"
    texte: str


class TestScenario(BaseModel):
    type: Literal["reception", "sortant"] = "reception"
    historique: list[MessageChat] = []
    message: str


class ReponseTest(BaseModel):
    reponse: str
    fin: bool
    action: str | None = None     # ex. rendez-vous qui serait réservé


class ConnaissanceCreation(BaseModel):
    titre: str = Field(min_length=1, max_length=300)
    contenu: str = Field(min_length=1, max_length=200_000)


class ConnaissanceSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    titre: str
    contenu: str
    source: str
    cree_le: datetime


class RechercheConnaissance(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class PassageTrouve(BaseModel):
    connaissance_id: int
    titre: str
    passage: str
    score: float


class QuestionSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    appel_id: int | None
    question: str
    statut: str
    cree_le: datetime


class ReponseQuestion(BaseModel):
    reponse: str = Field(min_length=1, max_length=5000)


class AgendaModif(BaseModel):
    agenda_actif: bool | None = None
    rdv_duree: int | None = Field(default=None, ge=5, le=480)
    jours_ouverts: str | None = Field(default=None, max_length=20)
    plages_horaires: str | None = Field(default=None, max_length=100)
    rappel_veille: bool | None = None
    google_agenda_id: str | None = Field(default=None, max_length=200)


class AgendaSortie(BaseModel):
    agenda_actif: bool
    rdv_duree: int
    jours_ouverts: str
    plages_horaires: str
    rappel_veille: bool
    google_agenda_id: str
    google_configure: bool          # la plateforme a un compte de service Google
    compte_service: str             # adresse avec laquelle partager l'agenda
    prochains_creneaux: list[str]


class RendezVousSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    debut: datetime
    fin: datetime
    nom: str
    telephone: str
    motif: str
    statut: str
    annule_par: str | None
    source: str
    rappel_statut: str
    rappel_prevu_le: datetime | None
    cree_le: datetime
    google_evenement_id: str | None


class MessageSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    role: str
    texte: str
    horodatage: datetime


class AppelResume(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    direction: str
    numero_appelant: str | None
    statut: str
    debut: datetime
    duree_secondes: int
    resume: str | None
    transfert_vers: str | None = None
    langue: str | None = None
    motif: str | None = None
    sentiment: str | None = None
    resultat: str | None = None


class AppelDetail(AppelResume):
    messages: list[MessageSortie]


class Statistiques(BaseModel):
    nombre_appels: int
    appels_recus: int
    appels_emis: int
    minutes_totales: float
    appels_aujourdhui: int
    contacts_restants: int
