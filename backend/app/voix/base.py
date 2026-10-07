"""Interfaces des moteurs d'IA.

Pour changer de fournisseur (ex. passer de Whisper local à une API payante),
il suffit d'écrire une nouvelle classe qui respecte l'une de ces interfaces
et de l'ajouter dans fabrique.py. Le reste de la plateforme ne change pas.
"""

from typing import AsyncIterator, Protocol

import numpy as np


class STT(Protocol):
    """Voix -> texte."""

    def transcrire(self, audio_16k: np.ndarray, contexte: str = "") -> str:
        """audio_16k : float32 mono, 16 000 Hz.
        contexte : mots que la personne risque de dire (noms, lieux...), pour mieux les reconnaître."""
        ...


class LLM(Protocol):
    """Le cerveau."""

    def flux(self, messages: list[dict]) -> AsyncIterator[str]:
        """Renvoie la réponse morceau par morceau."""
        ...

    async def completer(self, messages: list[dict]) -> str:
        """Renvoie la réponse complète."""
        ...


class TTS(Protocol):
    """Texte -> voix."""

    def synthetiser(self, texte: str, voix: str | None = None) -> tuple[np.ndarray, int]:
        """Renvoie (audio float32 mono, fréquence en Hz). voix : identifiant de voix choisi par le client."""
        ...
