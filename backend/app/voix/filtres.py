"""Whisper « invente » parfois des phrases quand il n'entend que du bruit ou du silence
(souvent des génériques de sous-titres). On les ignore pour que l'IA ne réponde pas à du vide."""

import re

PHRASES_FANTOMES = (
    "sous-titres réalisés par", "sous-titrage", "amara.org", "merci d'avoir regardé",
    "merci de votre attention", "abonnez-vous", "n'oubliez pas de vous abonner",
    "radio-canada", "♪",
)


def est_hallucination(texte: str) -> bool:
    t = texte.lower().strip()
    if not re.search(r"\w", t):
        return True
    return any(p in t for p in PHRASES_FANTOMES) and len(t) < 80
