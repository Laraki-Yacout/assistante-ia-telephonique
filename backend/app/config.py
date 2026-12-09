"""Réglages de la plateforme, lus depuis les variables d'environnement ou le fichier .env."""

import logging
import secrets
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Reglages(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    # Base de données (SQLite pour développer, PostgreSQL en production)
    database_url: str = "sqlite:///./donnees.db"

    # Sécurité
    cle_secrete: str = "change-moi-en-production"
    duree_token_heures: int = 24
    docs_api: bool = False                  # true : documentation de l'API visible sur /docs
    admin_email: str = "admin@exemple.com"
    admin_mot_de_passe: str = "admin"
    cle_interne: str = "cle-asterisk-a-changer"   # partagée avec Asterisk

    # Moteurs d'IA (interchangeables : voir app/voix/fabrique.py)
    #   local (sur le PC)  : whisper / ollama / piper
    #   en ligne, gratuits : groq    / groq   / edge   (bien plus naturels et rapides)
    stt_moteur: str = "whisper"
    llm_moteur: str = "ollama"
    tts_moteur: str = "piper"

    # Groq (gratuit, sans carte bancaire : https://console.groq.com/keys)
    groq_cle: str = ""
    # llama-3.3-70b-versatile a été arrêté par Groq le 16 août 2026 : remplacé par gpt-oss-120b
    groq_modele_llm: str = "openai/gpt-oss-120b"
    groq_modele_stt: str = "whisper-large-v3-turbo"

    # Voix Microsoft Edge (gratuites, sans compte)
    edge_voix: str = "fr-FR-DeniseNeural"   # voix par défaut si le client n'en a pas choisi
    edge_vitesse: str = "+0%"               # ex. "-5%" pour parler un peu plus lentement
    edge_hauteur: str = "+0Hz"

    # Couper la parole à l'IA (comme avec un humain). Mets false si tu testes sans casque.
    interruption: bool = True
    interruption_seuil: float = 0.03        # volume minimum de la voix de l'appelant
    interruption_duree: float = 0.4         # secondes de parole pour interrompre l'IA

    # Notifications après chaque appel (gratuites)
    smtp_hote: str = ""                     # ex. smtp.gmail.com
    smtp_port: int = 587
    smtp_utilisateur: str = ""
    smtp_mot_de_passe: str = ""             # Gmail : « mot de passe d'application »
    smtp_expediteur: str = ""
    telegram_bot_token: str = ""            # bot gratuit créé avec @BotFather

    # Appels depuis le navigateur (page de démo publique)
    max_appels_web: int = 3                 # appels navigateur en même temps (protège tes quotas gratuits)
    duree_max_demo: int = 180               # durée max d'un appel de démo publique (secondes)

    # Cerveau de secours si le principal ne répond pas (ex. limite Groq atteinte)
    llm_secours: str = ""                   # "mistral" pour l'activer
    mistral_cle: str = ""                   # gratuite : https://console.mistral.ai/api-keys
    mistral_modele: str = "mistral-small-latest"

    ollama_host: str = "http://localhost:11434"
    modele_llm: str = "qwen2.5:3b"
    ollama_garder_en_memoire: str = "24h"  # évite que l'IA « s'endorme » entre deux appels
    precharger_modeles: bool = True

    # Compréhension (Whisper)
    modele_whisper: str = "small"          # "medium" = comprend mieux, mais plus lent
    appareil_whisper: str = "cpu"          # "cuda" avec une carte NVIDIA
    whisper_precision: int = 5             # 1 = plus rapide, 5 = plus précis
    whisper_vocabulaire: str = (
        "Conversation téléphonique en français. Rendez-vous lundi, mardi, mercredi, jeudi, "
        "vendredi, samedi ou dimanche, le matin ou l'après-midi, à dix heures, à quatorze heures trente.")

    # Voix (Piper) — teste les réglages avec outils/comparer_voix.py
    voix_piper: str = "voices/fr_FR-siwis-medium.onnx"
    voix_locuteur: int | None = None       # pour les voix à plusieurs personnes (upmc, mls)
    voix_vitesse: float = 1.0              # plus grand = plus lent et posé (ex. 1.1)
    voix_expressivite: float = 0.667       # plus grand = intonation plus vivante (ex. 0.8)
    voix_variation: float = 0.8            # variation du rythme
    voix_pause_phrases: float = 0.15       # petite pause entre deux phrases (secondes)

    # Serveur d'appels (Asterisk se connecte ici en AudioSocket)
    audiosocket_hote: str = "127.0.0.1"   # Docker : 0.0.0.0 (voir docker-compose.yml)
    audiosocket_port: int = 9092

    # Comportement des appels
    silence_fin: float = 0.7               # secondes de silence = l'appelant a fini
    duree_max_parole: float = 20.0
    duree_max_appel: int = 600             # sécurité : 10 minutes max
    silence_relance: float = 10.0          # secondes de silence avant « Vous êtes toujours là ? »

    # Appels sortants (l'IA appelle les contacts)
    lanceur_sortant: str = "simulateur"    # "ami" (Asterisk) ou "simulateur" (outils/simuler_appel.py)
    ami_hote: str = "127.0.0.1"
    ami_port: int = 5038
    ami_utilisateur: str = "plateforme"
    ami_secret: str = "change-moi"
    canal_sortant: str = "PJSIP/{numero}@fournisseur"   # pour tester avec un softphone : PJSIP/testeur
    planificateur_actif: bool = True
    intervalle_planificateur: float = 5.0  # secondes entre deux vérifications
    max_appels_sortants_simultanes: int = 2
    max_tentatives: int = 3
    delai_entre_tentatives_minutes: int = 60
    delai_sonnerie: int = 45               # secondes avant de considérer « pas de réponse »
    fuseau_horaire: str = "Africa/Casablanca"

    # Google Agenda (compte de service, gratuit) : chemin du fichier clé JSON téléchargé
    google_compte_service: str = ""
    jours_creneaux: int = 7                 # créneaux proposés sur les N prochains jours


reglages = Reglages()

# ---------------------------------------------------------------- sécurité des réglages
# Valeurs d'exemple connues de tous (elles sont dans le code et dans .env.example) : jamais acceptées.
CLES_EXEMPLE = {"", "change-moi-en-production", "remplace-par-une-longue-chaine-aleatoire"}
MOTS_DE_PASSE_EXEMPLE = {"", "admin", "un-mot-de-passe-solide", "change-moi", "password", "motdepasse"}
CLES_INTERNES_EXEMPLE = {"", "cle-asterisk-a-changer", "cle-partagee-avec-asterisk"}
FICHIER_CLE = Path(__file__).resolve().parent.parent / ".cle_secrete"


def _cle_secrete_sure() -> str:
    """Si CLE_SECRETE est vide, trop courte ou laissée à sa valeur d'exemple, on en crée une aléatoire
    une fois pour toutes (fichier backend/.cle_secrete, jamais publié). Sinon n'importe qui pourrait
    fabriquer un jeton administrateur avec la clé d'exemple."""
    cle = reglages.cle_secrete.strip()
    if cle not in CLES_EXEMPLE and len(cle) >= 16:
        return cle
    try:
        if FICHIER_CLE.exists() and len(FICHIER_CLE.read_text().strip()) >= 32:
            return FICHIER_CLE.read_text().strip()
        cle = secrets.token_urlsafe(48)
        FICHIER_CLE.write_text(cle)
        logging.getLogger("securite").warning("CLE_SECRETE absente ou trop faible : clé aléatoire créée dans %s", FICHIER_CLE)
        return cle
    except OSError:
        return secrets.token_urlsafe(48)      # dossier en lecture seule : clé valable jusqu'au redémarrage


reglages.cle_secrete = _cle_secrete_sure()


def admin_mot_de_passe_valable() -> bool:
    mdp = reglages.admin_mot_de_passe
    return mdp.strip().lower() not in MOTS_DE_PASSE_EXEMPLE and len(mdp) >= 8


def cle_interne_par_defaut() -> bool:
    return reglages.cle_interne.strip() in CLES_INTERNES_EXEMPLE
