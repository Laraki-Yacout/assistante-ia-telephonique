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


def _options_modele(modele: str, max_tokens: int) -> dict:
    """Réglages propres à chaque famille de modèles.
    Les modèles « qui réfléchissent » (gpt-oss, qwen3) réfléchissent avant de répondre : au téléphone on veut
    la réflexion la plus courte possible, et jamais lue à voix haute."""
    if "gpt-oss" in modele:
        # la réflexion compte dans max_tokens : on laisse de la marge pour qu'il reste de la place à la réponse
        return {"max_tokens": max_tokens + 700,
                "extra_body": {"reasoning_effort": "low", "include_reasoning": False}}
    if "qwen" in modele:
        return {"max_tokens": max_tokens, "extra_body": {"reasoning_effort": "none", "reasoning_format": "hidden"}}
    return {"max_tokens": max_tokens}


def _sans_reflexion(morceaux_texte: list[str]) -> str:
    """Retire un éventuel bloc <think>…</think> (modèles qui écrivent leur réflexion dans la réponse)."""
    import re
    return re.sub(r"<think>.*?(</think>|$)", "", "".join(morceaux_texte), flags=re.DOTALL)


class _LLMCompatibleOpenAI:
    """Cerveau en ligne utilisant le format d'API d'OpenAI (Groq, Mistral...).
    Si le modèle choisi a été retiré par le fournisseur, on passe tout seul au suivant de la liste de secours."""

    MODELES_DE_SECOURS: tuple[str, ...] = ()

    def __init__(self, url: str, cle: str, modele: str):
        from openai import AsyncOpenAI
        self.modele = modele
        # max_retries=0 : si un modèle est saturé, on passe tout de suite au suivant au lieu d'attendre
        self.client = AsyncOpenAI(api_key=cle, base_url=url, timeout=20, max_retries=0)
        self._modeles = list(dict.fromkeys([modele, *self.MODELES_DE_SECOURS]))
        self._repos: dict[str, float] = {}      # modèle -> heure jusqu'à laquelle son quota est épuisé

    @staticmethod
    def _retire(erreur: Exception) -> bool:
        texte = str(erreur).lower()
        return any(m in texte for m in ("model_not_found", "decommissioned", "does not exist", "not found",
                                        "deprecated", "no longer supported"))

    @staticmethod
    def _quota(erreur: Exception) -> float | None:
        """Secondes d'attente si l'erreur est un quota atteint (429), sinon None."""
        if getattr(erreur, "status_code", None) != 429 and "rate limit" not in str(erreur).lower():
            return None
        reponse = getattr(erreur, "response", None)
        try:
            return min(3600.0, float(reponse.headers.get("retry-after")))
        except (AttributeError, TypeError, ValueError):
            return 30.0

    async def _creer(self, messages, max_tokens: int, **options):
        """Essaie les modèles dans l'ordre. Chaque modèle gratuit a son propre quota : quand l'un est saturé,
        le suivant prend le relais immédiatement, et le premier est réessayé quand son quota revient."""
        import time
        maintenant = time.monotonic()
        prets = [m for m in self._modeles if self._repos.get(m, 0) <= maintenant]
        ordre = prets or sorted(self._modeles, key=lambda m: self._repos.get(m, 0))[:1]
        derniere = None
        for modele in ordre:
            try:
                reponse = await self.client.chat.completions.create(
                    model=modele, messages=messages, **_options_modele(modele, max_tokens), **options)
                self.modele = modele
                return reponse
            except Exception as e:
                derniere = e
                if self._retire(e):
                    log.warning("Modèle %s retiré par le fournisseur : il est abandonné", modele)
                    if len(self._modeles) > 1:
                        self._modeles.remove(modele)
                    continue
                attente = self._quota(e)
                if attente is not None:
                    self._repos[modele] = time.monotonic() + attente
                    log.warning("Quota gratuit atteint pour %s (%.0f s) : modèle suivant", modele, attente)
                    continue
                raise
        raise derniere or RuntimeError("Aucun modèle disponible")

    async def flux(self, messages: list[dict]) -> AsyncIterator[str]:
        reponse = await self._creer(messages, 250, stream=True, temperature=0.6)
        dans_reflexion, tampon = False, ""
        async for morceau in reponse:
            if not (morceau.choices and morceau.choices[0].delta.content):
                continue
            tampon += morceau.choices[0].delta.content
            # on ne laisse jamais passer une réflexion <think>…</think> vers la voix
            while tampon:
                if dans_reflexion:
                    fin = tampon.find("</think>")
                    if fin < 0:
                        tampon = tampon[-8:]
                        break
                    tampon, dans_reflexion = tampon[fin + 8:], False
                else:
                    debut = tampon.find("<think>")
                    if debut < 0:
                        # on garde de côté un début possible de « <think> » coupé entre deux morceaux
                        dernier = tampon.rfind("<")
                        garde = dernier if dernier >= 0 and "<think>".startswith(tampon[dernier:]) else len(tampon)
                        if garde > 0:
                            yield tampon[:garde]
                        tampon = tampon[garde:]
                        break
                    if debut:
                        yield tampon[:debut]
                    tampon, dans_reflexion = tampon[debut + 7:], True
        if tampon and not dans_reflexion:
            yield tampon

    async def completer(self, messages: list[dict]) -> str:
        reponse = await self._creer(messages, 400, temperature=0.3)
        return _sans_reflexion([reponse.choices[0].message.content or ""]).strip()


class GroqLLM(_LLMCompatibleOpenAI):
    # du meilleur au plus léger ; utilisés seulement si le modèle choisi a été retiré par Groq
    # Chaque modèle gratuit de Groq a son propre quota (8 000 tokens/min, 200 000/jour fin 2026) :
    # les enchaîner triple la capacité. Du meilleur au plus rapide.
    MODELES_DE_SECOURS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")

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
