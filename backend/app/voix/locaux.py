"""Moteurs gratuits et locaux : Whisper, Ollama, Piper."""

import logging
from typing import AsyncIterator

import numpy as np

from ..config import reglages
from .filtres import est_hallucination

log = logging.getLogger("voix")


class WhisperSTT:
    def __init__(self):
        from faster_whisper import WhisperModel
        calcul = "float16" if reglages.appareil_whisper == "cuda" else "int8"
        self.modele = WhisperModel(reglages.modele_whisper, device=reglages.appareil_whisper, compute_type=calcul)

    def transcrire(self, audio_16k: np.ndarray, contexte: str = "") -> str:
        # Le « vocabulaire » aide Whisper à reconnaître les mots attendus (ex. « mardi » et pas « martyre »)
        indice = f"{reglages.whisper_vocabulaire} {contexte}".strip()
        segments, _ = self.modele.transcribe(
            audio_16k, language="fr", beam_size=reglages.whisper_precision, vad_filter=True,
            initial_prompt=indice or None, condition_on_previous_text=False)
        texte = " ".join(s.text.strip() for s in segments).strip()
        return "" if est_hallucination(texte) else texte

    def transcrire_langue(self, audio_16k: np.ndarray, contexte: str = "") -> tuple[str, str | None]:
        from ..langues import code_langue
        segments, info = self.modele.transcribe(audio_16k, beam_size=reglages.whisper_precision, vad_filter=True,
                                                condition_on_previous_text=False)
        langue = code_langue(info.language)
        if langue is None:
            return self.transcrire(audio_16k, contexte), "fr"
        texte = " ".join(s.text.strip() for s in segments).strip()
        return ("" if est_hallucination(texte) else texte), langue


class OllamaLLM:
    def __init__(self):
        from ollama import AsyncClient
        self.client = AsyncClient(host=reglages.ollama_host)

    async def flux(self, messages: list[dict]) -> AsyncIterator[str]:
        reponse = await self.client.chat(
            model=reglages.modele_llm, messages=messages, stream=True,
            keep_alive=reglages.ollama_garder_en_memoire, options={"temperature": 0.6})
        async for morceau in reponse:
            yield morceau["message"]["content"]

    async def completer(self, messages: list[dict]) -> str:
        reponse = await self.client.chat(
            model=reglages.modele_llm, messages=messages,
            keep_alive=reglages.ollama_garder_en_memoire, options={"temperature": 0.3})
        return reponse["message"]["content"]

    def rechauffer(self):
        """Charge le modèle en mémoire au démarrage, pour que le 1er appel ne soit pas lent."""
        from ollama import Client
        Client(host=reglages.ollama_host).chat(
            model=reglages.modele_llm, messages=[{"role": "user", "content": "Bonjour"}],
            keep_alive=reglages.ollama_garder_en_memoire, options={"num_predict": 1})
        log.info("Modèle %s prêt", reglages.modele_llm)


class PiperTTS:
    def __init__(self):
        try:
            from piper_tts import PiperVoice, SynthesisConfig
        except ImportError:
            from piper import PiperVoice, SynthesisConfig
        self.voix = PiperVoice.load(reglages.voix_piper)
        self.config = SynthesisConfig(
            speaker_id=reglages.voix_locuteur,
            length_scale=reglages.voix_vitesse,
            noise_scale=reglages.voix_expressivite,
            noise_w_scale=reglages.voix_variation,
        )
        self.taux = self.voix.config.sample_rate

    def synthetiser(self, texte: str, voix: str | None = None) -> tuple[np.ndarray, int]:
        """voix : ignoré (Piper utilise la voix choisie dans .env)."""
        morceaux = list(self.voix.synthesize(texte, syn_config=self.config))
        if not morceaux:
            return np.zeros(0, dtype=np.float32), self.taux
        audio = np.concatenate([m.audio_float_array for m in morceaux]).astype(np.float32)
        pause = np.zeros(int(self.taux * reglages.voix_pause_phrases), dtype=np.float32)
        return np.concatenate([audio, pause]), morceaux[0].sample_rate
