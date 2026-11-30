"""Tables de la base de données.

Client  : une entreprise qui paie l'abonnement (son mode, ses scénarios, son numéro).
Contact : une personne que l'IA doit appeler pour un client (appels sortants).
Appel   : un appel reçu (entrant) ou passé (sortant) pour un client.
Message : une phrase dite pendant un appel (par l'IA ou par l'interlocuteur).
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

# Modes possibles pour un client
RECEPTION, APPELS, LES_DEUX = "reception", "appels", "les_deux"
MODES = (RECEPTION, APPELS, LES_DEUX)

SCENARIO_DEFAUT = """Tu es l'assistante téléphonique de l'entreprise.
Tu réponds aux appels en français, avec un ton chaleureux et professionnel.

=== DÉROULEMENT ===
1. Demande le nom de l'appelant.
2. Demande la raison de son appel.
3. Réponds à sa question, ou prends un message.
4. Récapitule, remercie et dis au revoir.

=== INFORMATIONS ===
- Horaires : du lundi au vendredi, de 9h à 18h.

=== RÈGLES ===
- Si tu ne connais pas une information, ne l'invente pas : propose de prendre un message.
"""

SCENARIO_SORTANT_DEFAUT = """Tu es l'assistante de l'entreprise. C'est TOI qui appelles la personne.
Tu parles en français, avec un ton chaleureux, poli et bref.

=== BUT DE L'APPEL ===
Rappeler à la personne son rendez-vous et lui demander de le confirmer.

=== DÉROULEMENT ===
1. Vérifie que tu parles bien à la bonne personne.
2. Explique pourquoi tu appelles.
3. Demande une confirmation. Si elle veut changer, note ses disponibilités.
4. Remercie et dis au revoir.

=== RÈGLES ===
- Si la personne ne veut pas parler, excuse-toi poliment et termine l'appel.
- Si ce n'est pas la bonne personne, excuse-toi et termine l'appel.
"""


def maintenant():
    return datetime.now(timezone.utc)


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    mot_de_passe_hash: Mapped[str] = mapped_column(String(200))
    numero_telephone: Mapped[str | None] = mapped_column(String(30), unique=True, index=True, nullable=True)
    mode: Mapped[str] = mapped_column(String(20), default=RECEPTION)
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    # Mots que les interlocuteurs risquent de dire (noms des médecins, rues, produits...),
    # donnés à la reconnaissance vocale pour qu'elle les comprenne mieux
    vocabulaire: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Voix de l'assistante (vide = voix par défaut de la plateforme)
    voix: Mapped[str] = mapped_column(String(100), default="", server_default="")
    nom_assistante: Mapped[str] = mapped_column(String(60), default="Sara", server_default="Sara")
    # Numéro d'un humain de l'équipe : l'IA peut lui transférer l'appel (vide = pas de transfert)
    numero_transfert: Mapped[str] = mapped_column(String(30), default="", server_default="")
    # l'assistante comprend et répond aussi en arabe / darija et en anglais
    multilingue: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # catégorie affichée sur la page de démo : sante, ecommerce, restaurant, immobilier, beaute, auto, autre
    secteur: Mapped[str] = mapped_column(String(30), default="autre", server_default="autre")
    # Notifications après chaque appel
    notif_actif: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    notif_email: Mapped[str] = mapped_column(String(200), default="", server_default="")
    notif_telegram: Mapped[str] = mapped_column(String(50), default="", server_default="")   # chat id
    # Visible sur la page de démo publique (n'importe qui peut appeler l'assistante depuis le navigateur)
    demo_publique: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    # Agenda : prise de rendez-vous pendant les appels
    agenda_actif: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    rdv_duree: Mapped[int] = mapped_column(Integer, default=30, server_default="30")          # minutes
    jours_ouverts: Mapped[str] = mapped_column(String(20), default="1,2,3,4,5", server_default="1,2,3,4,5")
    plages_horaires: Mapped[str] = mapped_column(String(100), default="09:00-13:00,15:00-19:00",
                                                 server_default="09:00-13:00,15:00-19:00")
    rappel_veille: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")   # l'IA rappelle la veille
    google_agenda_id: Mapped[str] = mapped_column(String(200), default="", server_default="")

    # Réception : l'IA répond aux appels
    scenario: Mapped[str] = mapped_column(Text, default=SCENARIO_DEFAUT)
    premiere_phrase: Mapped[str] = mapped_column(Text, default="Bonjour, comment puis-je vous aider ?")

    # Appels sortants : l'IA appelle les contacts
    scenario_sortant: Mapped[str] = mapped_column(Text, default=SCENARIO_SORTANT_DEFAUT)
    premiere_phrase_sortante: Mapped[str] = mapped_column(
        Text, default="Bonjour, je suis bien avec {nom} ? Je vous appelle de la part de l'entreprise.")
    campagne_active: Mapped[bool] = mapped_column(Boolean, default=False)
    heure_debut: Mapped[int] = mapped_column(Integer, default=9)    # appels autorisés de...
    heure_fin: Mapped[int] = mapped_column(Integer, default=19)     # ...à (heure locale)

    appels: Mapped[list["Appel"]] = relationship(back_populates="client", cascade="all, delete-orphan")
    contacts: Mapped[list["Contact"]] = relationship(back_populates="client", cascade="all, delete-orphan")
    rendez_vous: Mapped[list["RendezVous"]] = relationship(back_populates="client", cascade="all, delete-orphan")
    connaissances: Mapped[list["Connaissance"]] = relationship(cascade="all, delete-orphan")
    questions: Mapped[list["QuestionSansReponse"]] = relationship(cascade="all, delete-orphan")

    @property
    def recoit(self) -> bool:
        return self.mode in (RECEPTION, LES_DEUX)

    @property
    def appelle(self) -> bool:
        return self.mode in (APPELS, LES_DEUX)


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    nom: Mapped[str] = mapped_column(String(200), default="")
    numero: Mapped[str] = mapped_column(String(30))
    # a_appeler / en_cours / termine / sans_reponse (sera rappelé) / echec (abandonné)
    statut: Mapped[str] = mapped_column(String(20), default="a_appeler", index=True)
    tentatives: Mapped[int] = mapped_column(Integer, default=0)
    dernier_essai: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
    # Appel programmé (ex. rappel de rendez-vous la veille) : pas avant cette date
    planifie_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    details: Mapped[str] = mapped_column(Text, default="", server_default="")   # infos données à l'IA
    # issue de l'appel sortant, donnée par l'IA : confirmee, annulee, modifiee, rappeler, pas_interesse, interesse
    issue: Mapped[str | None] = mapped_column(String(30), nullable=True)
    issue_detail: Mapped[str] = mapped_column(Text, default="", server_default="")
    rendez_vous_id: Mapped[int | None] = mapped_column(ForeignKey("rendez_vous.id", ondelete="SET NULL"),
                                                      nullable=True)   # rappel lié à ce rendez-vous

    client: Mapped[Client] = relationship(back_populates="contacts")


class Connaissance(Base):
    """Une fiche de la base de connaissances (FAQ, tarifs, procédure, document importé...)."""
    __tablename__ = "connaissances"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    titre: Mapped[str] = mapped_column(String(300))
    contenu: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(30), default="manuel")   # manuel / fichier / question
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


class QuestionSansReponse(Base):
    """Question à laquelle l'IA n'a pas su répondre : le client y répond, et l'IA saura la prochaine fois."""
    __tablename__ = "questions_sans_reponse"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    appel_id: Mapped[int | None] = mapped_column(ForeignKey("appels.id", ondelete="SET NULL"), nullable=True)
    question: Mapped[str] = mapped_column(Text)
    statut: Mapped[str] = mapped_column(String(20), default="ouverte")   # ouverte / traitee / ignoree
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


class RendezVous(Base):
    __tablename__ = "rendez_vous"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    appel_id: Mapped[int | None] = mapped_column(ForeignKey("appels.id", ondelete="SET NULL"), nullable=True)
    debut: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    fin: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    nom: Mapped[str] = mapped_column(String(200), default="")
    telephone: Mapped[str] = mapped_column(String(30), default="")
    motif: Mapped[str] = mapped_column(String(300), default="")
    statut: Mapped[str] = mapped_column(String(20), default="confirme")   # confirme / annule
    annule_par: Mapped[str | None] = mapped_column(String(20), nullable=True)   # client / cabinet
    # par où le rendez-vous a été pris : appel_recu / appel_emis / navigateur / rappel / demo
    source: Mapped[str] = mapped_column(String(20), default="appel_recu", server_default="appel_recu")
    # rappel de la veille : aucun / prevu / en_cours / confirme / joint / sans_reponse / annule / deplace
    rappel_statut: Mapped[str] = mapped_column(String(20), default="aucun", server_default="aucun")
    rappel_prevu_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    google_evenement_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    client: Mapped[Client] = relationship(back_populates="rendez_vous")


class Appel(Base):
    __tablename__ = "appels"

    id: Mapped[int] = mapped_column(primary_key=True)
    uuid: Mapped[str] = mapped_column(String(36), unique=True, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    direction: Mapped[str] = mapped_column(String(10), default="entrant")   # entrant / sortant
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    numero_appelant: Mapped[str | None] = mapped_column(String(30), nullable=True)  # l'autre personne
    # en_attente / en_cours / termine / sans_reponse
    statut: Mapped[str] = mapped_column(String(20), default="en_attente")
    debut: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
    fin: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duree_secondes: Mapped[int] = mapped_column(Integer, default=0)
    resume: Mapped[str | None] = mapped_column(Text, nullable=True)
    transfert_vers: Mapped[str | None] = mapped_column(String(30), nullable=True)
    langue: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # analyse de l'appel (statistiques)
    motif: Mapped[str | None] = mapped_column(String(60), nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String(20), nullable=True)   # positif / neutre / negatif
    resultat: Mapped[str | None] = mapped_column(String(30), nullable=True)

    client: Mapped[Client] = relationship(back_populates="appels")
    contact: Mapped[Contact | None] = relationship()
    messages: Mapped[list["Message"]] = relationship(
        back_populates="appel", cascade="all, delete-orphan", order_by="Message.id"
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    appel_id: Mapped[int] = mapped_column(ForeignKey("appels.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # "ia" ou "appelant" (l'interlocuteur)
    texte: Mapped[str] = mapped_column(Text)
    horodatage: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    appel: Mapped[Appel] = relationship(back_populates="messages")
