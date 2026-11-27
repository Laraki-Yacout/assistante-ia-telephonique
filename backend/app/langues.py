"""Assistante multilingue : français, arabe / darija marocaine et anglais.

La langue de la personne est détectée à chaque phrase (Whisper) ; l'IA répond dans la même langue
et la voix change automatiquement (voix marocaine pour l'arabe et la darija).
"""

import re

LANGUES = ("fr", "ar", "en")
NOMS_LANGUES = {"fr": "français", "ar": "arabe / darija", "en": "anglais"}

# Whisper renvoie parfois le nom complet de la langue (« french ») au lieu du code
_NOMS_WHISPER = {"french": "fr", "arabic": "ar", "english": "en"}

VOIX_ARABE = {"femme": "ar-MA-MounaNeural", "homme": "ar-MA-JamalNeural"}
VOIX_ANGLAIS = {"femme": "en-US-AvaMultilingualNeural", "homme": "en-US-AndrewMultilingualNeural"}
_VOIX_HOMMES = ("Henri", "Remy", "Jamal", "Andrew", "Guy", "Fabrice", "Gerard")

_ARABE = re.compile(r"[؀-ۿ]")

PHRASES = {
    "pas_entendu": {
        "fr": ["Pardon, je n'ai pas bien entendu. Vous pouvez répéter ?",
               "Excusez-moi, la ligne a coupé un instant. Vous disiez ?"],
        "ar": ["سمح ليا، ما سمعتكش مزيان. عاود عافاك؟", "سمح ليا، الخط تقطع شوية. شنو قلتي؟"],
        "en": ["Sorry, I didn't catch that. Could you repeat?", "Sorry, the line cut out for a second. You were saying?"],
    },
    "relance": {"fr": ["Allô ? Vous êtes toujours là ?"], "ar": ["ألو؟ واش مازال معايا؟"],
                "en": ["Hello? Are you still there?"]},
    "silence_fin": {
        "fr": ["Je n'entends plus rien, je vais raccrocher. N'hésitez pas à rappeler. Bonne journée !"],
        "ar": ["ما بقيتش كنسمع والو، غادي نقطع. عيط علينا إلا احتاجيتي شي حاجة. نهارك مبروك!"],
        "en": ["I can't hear you anymore, so I'll hang up. Feel free to call back. Have a nice day!"],
    },
    "erreur": {"fr": ["Excusez-moi, je n'ai pas bien compris. Pouvez-vous répéter ?"],
               "ar": ["سمح ليا، ما فهمتش مزيان. عاود عافاك؟"],
               "en": ["Sorry, I didn't quite understand. Could you say that again?"]},
}

REGLE_MULTILINGUE = """
# LANGUE
- Réponds toujours dans la langue de la dernière phrase de la personne : français, darija marocaine ou anglais.
- Si elle parle darija (arabe marocain), réponds en darija naturelle comme au Maroc, écrite en lettres arabes,
  pas en arabe classique. Exemple : « مرحبا، أنا سارة. كيفاش نقدر نعاونك؟ », « واخا، غادي نشوف ليك المواعيد ».
- Si elle mélange darija et français, tu peux faire pareil, comme on parle au Maroc.
- En darija ou en anglais, garde les mêmes règles : phrases courtes, nombres et heures en toutes lettres.
- Les codes d'action restent toujours en français, entre crochets.
"""


def code_langue(valeur: str | None) -> str | None:
    """« French », « fr », « fr-FR » -> « fr ». None si la langue n'est pas gérée."""
    if not valeur:
        return None
    v = str(valeur).strip().lower()
    v = _NOMS_WHISPER.get(v, v[:2])
    return v if v in LANGUES else None


def langue_du_texte(texte: str, defaut: str = "fr") -> str:
    """Langue d'une phrase écrite par l'IA : arabe si elle est surtout en lettres arabes."""
    lettres = [c for c in texte if c.isalpha()]
    if lettres and sum(1 for c in lettres if _ARABE.match(c)) / len(lettres) > 0.3:
        return "ar"
    return "en" if defaut == "en" else "fr"


def voix_pour(langue: str, voix_client: str | None) -> str | None:
    """Voix à utiliser pour une phrase : la voix du client en français, une voix adaptée sinon."""
    if langue == "fr" or not voix_client and langue not in ("ar", "en"):
        return voix_client
    genre = "homme" if voix_client and any(n in voix_client for n in _VOIX_HOMMES) else "femme"
    if langue == "ar":
        return VOIX_ARABE[genre]
    if voix_client and "Multilingual" in voix_client:
        return voix_client          # les voix « multilingues » parlent déjà anglais naturellement
    return VOIX_ANGLAIS[genre]


def phrase(cle: str, langue: str, numero: int = 0) -> str:
    choix = PHRASES[cle].get(langue) or PHRASES[cle]["fr"]
    return choix[numero % len(choix)]
