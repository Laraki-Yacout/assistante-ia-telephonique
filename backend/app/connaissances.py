"""Base de connaissances d'un client et moteur de recherche (RAG gratuit).

Le client y met autant d'informations qu'il veut (FAQ, tarifs, procédures, PDF...).
À chaque question de l'interlocuteur, on retrouve les 3 passages les plus utiles
avec l'algorithme BM25 (celui des moteurs de recherche classiques) et on les donne à l'IA.
Gratuit, instantané, sans service externe, et explicable (on voit pourquoi un passage sort).
"""

import math
import re
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select

from .database import SessionLocale
from .models import Connaissance

TAILLE_PASSAGE = 700          # caractères par passage
NB_PASSAGES = 3

MOTS_VIDES = set("""
a ai aie ainsi alors au aucun aussi autre aux avec avez avoir avons bon c ca car ce cela celle celui ces cet cette
chez ci comme comment d dans de des deja depuis donc dont du elle elles en encore est et etait ete etre eu fait faire
il ils j je jusqu l la le les leur leurs lui m ma mais me meme mes moi mon n ne ni nos notre nous on ont ou par pas
peu peut peux plus pour pourquoi pouvez quand que quel quelle quelles quels qui quoi s sa sans se ses si son sont
sur t ta te tes toi ton tous tout tres tu un une vos votre vous y voudrais veux voudrait savoir dire bonjour merci
oui non svp plait est-ce qu est-ce-que
""".split())

# Mots différents pour dire la même chose : la question est élargie à tout le groupe.
GROUPES_SYNONYMES = [
    "garer stationner stationnement parking voiture",
    "payer paiement reglement regler carte especes cheque",
    "prix tarif tarifs cout coute couter combien cher dirhams",
    "horaires horaire ouvert ouverts ouverture ferme fermeture heures",
    "adresse situe trouve trouver acces venir aller localisation tramway tram bus",
    "rembourse remboursement mutuelle assurance cnss cnops",
    "urgence urgent urgences garde",
    "enfant enfants bebe fils fille pediatrique",
    "annuler annulation reporter deplacer decaler",
    "rendez-vous rdv consultation creneau",
    "livraison livrer emporter",
    "reservation reserver table",
]


def _normaliser(texte: str) -> list[str]:
    """Minuscules, sans accents, sans mots vides, avec une racine simple (pluriels, terminaisons)."""
    texte = unicodedata.normalize("NFD", texte.lower())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    mots = []
    for mot in re.findall(r"[a-z0-9]+", texte):
        if mot in MOTS_VIDES or len(mot) < 2:
            continue
        if len(mot) > 4 and mot[-1] in "sx":
            mot = mot[:-1]
        mots.append(mot[:7])                       # racine : « parkings », « parking » -> « parking »
    return mots


_SYNONYMES: dict[str, set[str]] = {}
for _groupe in GROUPES_SYNONYMES:
    _racines = {r for mot in _groupe.split() for r in _normaliser(mot)}
    for _r in _racines:
        _SYNONYMES.setdefault(_r, set()).update(_racines)


def _termes_question(question: str) -> dict[str, float]:
    """Mots de la question (poids 1) + leurs synonymes (poids 0,6)."""
    termes: dict[str, float] = {}
    for t in _normaliser(question):
        termes[t] = 1.0
    for t in list(termes):
        for syn in _SYNONYMES.get(t, ()):
            termes.setdefault(syn, 0.6)
    return termes


def decouper(titre: str, contenu: str) -> list[str]:
    """Coupe un long texte en passages d'environ 700 caractères, sans couper les paragraphes."""
    paragraphes = [p.strip() for p in re.split(r"\n\s*\n|\n(?=[-•*] )", contenu or "") if p.strip()]
    passages, courant = [], ""
    for p in paragraphes:
        while len(p) > TAILLE_PASSAGE * 1.5:       # paragraphe très long : coupe aux phrases
            coupe = p.rfind(". ", 0, TAILLE_PASSAGE) + 1 or TAILLE_PASSAGE
            if courant:
                passages.append(courant)
                courant = ""
            passages.append(p[:coupe].strip())
            p = p[coupe:].strip()
        if courant and len(courant) + len(p) > TAILLE_PASSAGE:
            passages.append(courant)
            courant = p
        else:
            courant = f"{courant}\n{p}".strip()
    if courant:
        passages.append(courant)
    return [f"{titre}\n{p}" if titre and not p.startswith(titre) else p for p in passages] or [titre]


@dataclass
class Resultat:
    connaissance_id: int
    titre: str
    passage: str
    score: float


class _Index:
    """Index BM25 des passages d'un client."""

    def __init__(self, entrees: list[tuple[int, str, str]]):
        self.passages: list[tuple[int, str, str]] = []
        for cid, titre, contenu in entrees:
            for p in decouper(titre, contenu):
                self.passages.append((cid, titre, p))
        self.mots = [Counter(_normaliser(p)) for _, _, p in self.passages]
        self.longueurs = [sum(c.values()) for c in self.mots]
        self.moyenne = (sum(self.longueurs) / len(self.longueurs)) if self.longueurs else 1
        df = Counter(m for c in self.mots for m in c)
        n = len(self.passages)
        self.idf = {m: math.log(1 + (n - f + 0.5) / (f + 0.5)) for m, f in df.items()}

    def chercher(self, question: str, n: int) -> list[Resultat]:
        termes = _termes_question(question)
        k1, b = 1.5, 0.75
        scores = []
        for i, compte in enumerate(self.mots):
            s = 0.0
            for t, poids in termes.items():
                f = compte.get(t, 0)
                if f:
                    s += poids * self.idf[t] * f * (k1 + 1) / (f + k1 * (1 - b + b * self.longueurs[i] / self.moyenne))
            if s > 0:
                scores.append((s, i))
        scores.sort(reverse=True)
        if not scores:
            return []
        meilleur = scores[0][0]
        return [Resultat(self.passages[i][0], self.passages[i][1], self.passages[i][2], round(s, 2))
                for s, i in scores[:n] if s >= max(0.1, meilleur * 0.35)]


_cache: dict[int, _Index] = {}
_verrou = threading.Lock()


def invalider(client_id: int):
    """À appeler quand la base d'un client change."""
    with _verrou:
        _cache.pop(client_id, None)


def _index(client_id: int) -> _Index:
    with _verrou:
        if client_id not in _cache:
            with SessionLocale() as db:
                entrees = [(c.id, c.titre, c.contenu) for c in db.scalars(
                    select(Connaissance).where(Connaissance.client_id == client_id))]
            _cache[client_id] = _Index(entrees)
        return _cache[client_id]


def chercher(client_id: int, question: str, n: int = NB_PASSAGES) -> list[Resultat]:
    if not question.strip():
        return []
    return _index(client_id).chercher(question, n)


def contexte_pour_ia(client_id: int, question: str) -> str:
    """Passages utiles pour la dernière question, ajoutés aux instructions de l'IA."""
    resultats = chercher(client_id, question)
    if not resultats:
        return ""
    extraits = "\n\n".join(f"[{i}] {r.passage}" for i, r in enumerate(resultats, 1))
    return ("\n\n=== BASE DE CONNAISSANCES (extraits trouvés pour la dernière question) ===\n"
            f"{extraits}\n"
            "Utilise ces informations si elles répondent à la question. Reformule-les simplement, à l'oral.\n")


def extraire_texte_pdf(donnees: bytes) -> str:
    import io

    from pypdf import PdfReader
    lecteur = PdfReader(io.BytesIO(donnees))
    return "\n\n".join((page.extract_text() or "").strip() for page in lecteur.pages)
