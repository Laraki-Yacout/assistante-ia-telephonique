"""Choisit et garde en mémoire les moteurs d'IA (chargés une seule fois)."""

import logging

from ..config import reglages

log = logging.getLogger("voix")
_cache: dict = {}

# Pour ajouter un fournisseur : écrire la classe, puis l'ajouter ici.
MOTEURS = {
    "stt": {"whisper": "app.voix.locaux:WhisperSTT", "groq": "app.voix.en_ligne:GroqSTT"},
    "llm": {"ollama": "app.voix.locaux:OllamaLLM", "groq": "app.voix.en_ligne:GroqLLM",
            "mistral": "app.voix.en_ligne:MistralLLM"},
    "tts": {"piper": "app.voix.locaux:PiperTTS", "edge": "app.voix.en_ligne:EdgeTTS"},
}


def _charger(type_, nom):
    import importlib
    chemin = MOTEURS[type_].get(nom)
    if chemin is None:
        raise ValueError(f"Moteur {type_} inconnu : {nom}")
    module, classe = chemin.split(":")
    log.info("Chargement du moteur %s : %s", type_, nom)
    return getattr(importlib.import_module(module), classe)()


def _obtenir(type_, nom):
    if type_ not in _cache:
        _cache[type_] = _charger(type_, nom)
    return _cache[type_]


def stt():
    return _obtenir("stt", reglages.stt_moteur)


def llm():
    if "llm" not in _cache:
        principal = _charger("llm", reglages.llm_moteur)
        if reglages.llm_secours and reglages.llm_secours != reglages.llm_moteur:
            from .secours import LLMAvecSecours
            try:
                principal = LLMAvecSecours(principal, _charger("llm", reglages.llm_secours))
                log.info("Cerveau de secours activé : %s", reglages.llm_secours)
            except Exception as e:
                log.error("Cerveau de secours indisponible : %s", e)
        _cache["llm"] = principal
    return _cache["llm"]


def tts():
    return _obtenir("tts", reglages.tts_moteur)


def voix_disponibles() -> list[tuple[str, str]]:
    """Voix que les clients peuvent choisir (vide si le moteur n'en propose pas)."""
    try:
        moteur = tts()
    except Exception:
        return []
    return list(moteur.voix_disponibles()) if hasattr(moteur, "voix_disponibles") else []


def definir(stt_=None, llm_=None, tts_=None):
    """Remplace les moteurs (utilisé par les tests)."""
    if stt_:
        _cache["stt"] = stt_
    if llm_:
        _cache["llm"] = llm_
    if tts_:
        _cache["tts"] = tts_


def precharger():
    for f in (stt, llm, tts):
        try:
            moteur = f()
            if hasattr(moteur, "rechauffer"):
                moteur.rechauffer()
        except Exception as e:  # la plateforme démarre quand même
            log.error("Impossible de charger un moteur : %s", e)
