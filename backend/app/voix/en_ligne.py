"""Moteurs en ligne GRATUITS, bien plus naturels et rapides que les moteurs locaux.

- GroqSTT  : Whisper Large v3 Turbo sur les serveurs de Groq (oreilles)
- GroqLLM  : Llama 3.3 70B sur les serveurs de Groq (cerveau, réponse en moins d'une seconde)
- MistralLLM : modèles Mistral (cerveau de secours, offre gratuite « Experiment »)
- EdgeTTS  : voix neuronales de Microsoft Edge (voix très naturelle, sans compte)

Clé Groq gratuite, sans carte bancaire : https://console.groq.com/keys
"""

import asyncio
import io
import logging
import wave
from typing import AsyncIterator

import numpy as np

from ..config import reglages
from .filtres import est_hallucination

log = logging.getLogger("voix")
GROQ_URL = "https://api.groq.com/openai/v1"

# Voix françaises proposées dans le tableau de bord
VOIX_EDGE = [
    ("fr-FR-DeniseNeural", "Denise — femme, France"),
    ("fr-FR-VivienneMultilingualNeural", "Vivienne — femme, France (très naturelle)"),
    ("fr-FR-EloiseNeural", "Éloïse — femme, France (voix jeune)"),
    ("fr-FR-HenriNeural", "Henri — homme, France"),
    ("fr-FR-RemyMultilingualNeural", "Rémy — homme, France (très naturel)"),
    ("fr-BE-CharlineNeural", "Charline — femme, Belgique"),
    ("fr-CH-ArianeNeural", "Ariane — femme, Suisse"),
    ("fr-CA-SylvieNeural", "Sylvie — femme, Québec"),
    ("ar-MA-MounaNeural", "Mouna — femme, Maroc (arabe / darija)"),
    ("ar-MA-JamalNeural", "Jamal — homme, Maroc (arabe / darija)"),
]


def _verifier_cle():
    if not reglages.groq_cle:
        raise RuntimeError("GROQ_CLE manquante dans le fichier .env (clé gratuite sur console.groq.com/keys)")


class GroqSTT:
    def __init__(self):
        from openai import OpenAI
        _verifier_cle()
        self.client = OpenAI(api_key=reglages.groq_cle, base_url=GROQ_URL, timeout=15, max_retries=1)

    @staticmethod
    def _wav(audio_16k: np.ndarray) -> bytes:
        tampon = io.BytesIO()
        with wave.open(tampon, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(16000)
            f.writeframes((np.clip(audio_16k, -1, 1) * 32767).astype("<i2").tobytes())
        return tampon.getvalue()

    def transcrire(self, audio_16k: np.ndarray, contexte: str = "") -> str:
        indice = f"{reglages.whisper_vocabulaire} {contexte}".strip()
        texte = self.client.audio.transcriptions.create(
            file=("parole.wav", self._wav(audio_16k), "audio/wav"), model=reglages.groq_modele_stt,
            language="fr", prompt=indice[:800], response_format="text", temperature=0)
        texte = str(texte).strip()
        return "" if est_hallucination(texte) else texte

    def transcrire_langue(self, audio_16k: np.ndarray, contexte: str = "") -> tuple[str, str | None]:
        """Transcription avec détection de la langue (français, arabe / darija, anglais)."""
        from ..langues import code_langue
        reponse = self.client.audio.transcriptions.create(
            file=("parole.wav", self._wav(audio_16k), "audio/wav"), model=reglages.groq_modele_stt,
            response_format="verbose_json", temperature=0)
        langue = code_langue(getattr(reponse, "language", None))
        if langue is None:
            # langue inattendue (souvent une erreur de détection) : on retente en français
            return self.transcrire(audio_16k, contexte), "fr"
        texte = str(reponse.text).strip()
        return ("" if est_hallucination(texte) else texte), langue


class _LLMCompatibleOpenAI:
    """Cerveau en ligne utilisant le format d'API d'OpenAI (Groq, Mistral...)."""

    def __init__(self, url: str, cle: str, modele: str):
        from openai import AsyncOpenAI
        self.modele = modele
        self.client = AsyncOpenAI(api_key=cle, base_url=url, timeout=20, max_retries=1)

    async def flux(self, messages: list[dict]) -> AsyncIterator[str]:
        reponse = await self.client.chat.completions.create(
            model=self.modele, messages=messages, stream=True, temperature=0.6, max_tokens=250)
        async for morceau in reponse:
            if morceau.choices and morceau.choices[0].delta.content:
                yield morceau.choices[0].delta.content

    async def completer(self, messages: list[dict]) -> str:
        reponse = await self.client.chat.completions.create(
            model=self.modele, messages=messages, temperature=0.3, max_tokens=400)
        return reponse.choices[0].message.content or ""


class GroqLLM(_LLMCompatibleOpenAI):
    def __init__(self):
        _verifier_cle()
        super().__init__(GROQ_URL, reglages.groq_cle, reglages.groq_modele_llm)


class MistralLLM(_LLMCompatibleOpenAI):
    """Mistral (gratuit avec l'offre Experiment) : https://console.mistral.ai/api-keys"""

    def __init__(self):
        if not reglages.mistral_cle:
            raise RuntimeError("MISTRAL_CLE manquante dans le fichier .env")
        super().__init__("https://api.mistral.ai/v1", reglages.mistral_cle, reglages.mistral_modele)


class EdgeTTS:
    TAUX = 24000

    def __init__(self):
        import edge_tts  # noqa: F401  (vérifie que le paquet est installé)
        import miniaudio  # noqa: F401

    async def _mp3(self, texte: str, voix: str) -> bytes:
        import edge_tts
        com = edge_tts.Communicate(texte, voix, rate=reglages.edge_vitesse, pitch=reglages.edge_hauteur)
        morceaux = [m["data"] async for m in com.stream() if m["type"] == "audio"]
        return b"".join(morceaux)

    def synthetiser(self, texte: str, voix: str | None = None) -> tuple[np.ndarray, int]:
        import miniaudio
        voix = voix or reglages.edge_voix
        try:
            mp3 = asyncio.run(self._mp3(texte, voix))
        except Exception as e:
            if voix == reglages.edge_voix:
                raise
            log.warning("Voix %s indisponible (%s), voix par défaut utilisée", voix, e)
            mp3 = asyncio.run(self._mp3(texte, reglages.edge_voix))
        son = miniaudio.decode(mp3, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1,
                               sample_rate=self.TAUX)
        audio = np.asarray(son.samples, dtype=np.float32) / 32768.0
        pause = np.zeros(int(self.TAUX * reglages.voix_pause_phrases), dtype=np.float32)
        return np.concatenate([audio, pause]), self.TAUX

    @staticmethod
    def voix_disponibles():
        return VOIX_EDGE
