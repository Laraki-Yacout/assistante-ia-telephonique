"""« Apprendre de mon site » : l'assistante lit le site de l'entreprise et en fait sa base de connaissances.

On lit la page d'accueil puis quelques pages du même site (contact, tarifs, services, FAQ...),
on garde le texte utile (sans menus, scripts ni pieds de page) et chaque page devient une fiche.
"""

import ipaddress
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urldefrag, urlparse

import httpx

MAX_PAGES = 12
MAX_OCTETS = 2_000_000
# pages à lire en priorité : ce sont celles qui répondent aux questions des appelants
MOTS_PRIORITAIRES = ("contact", "tarif", "prix", "service", "faq", "question", "horaire", "acces", "accès",
                     "about", "propos", "equipe", "équipe", "menu", "carte", "offre", "prestation", "livraison",
                     "retour", "paiement", "rendez", "reservation", "réservation")
_IGNORER = ("script", "style", "noscript", "svg", "nav", "footer", "header", "form", "iframe", "template")
_BLOCS = ("p", "div", "section", "article", "li", "br", "h1", "h2", "h3", "h4", "tr", "td", "th", "dd", "dt")


@dataclass
class Page:
    url: str
    titre: str
    texte: str


class _Lecteur(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titre, self.morceaux, self.liens = "", [], []
        self._ignorer, self._dans_titre = 0, False

    def handle_starttag(self, tag, attrs):
        if tag in _IGNORER:
            self._ignorer += 1
        elif tag == "title":
            self._dans_titre = True
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.liens.append(href)
        if tag in _BLOCS:
            self.morceaux.append("\n")

    def handle_endtag(self, tag):
        if tag in _IGNORER and self._ignorer:
            self._ignorer -= 1
        elif tag == "title":
            self._dans_titre = False
        if tag in _BLOCS:
            self.morceaux.append("\n")

    def handle_data(self, data):
        if self._dans_titre:
            self.titre += data
        elif not self._ignorer:
            self.morceaux.append(data)

    def texte(self) -> str:
        lignes = [re.sub(r"\s+", " ", l).strip() for l in "".join(self.morceaux).split("\n")]
        utiles, vues = [], set()
        for l in lignes:
            # on garde les lignes qui ont du sens, sans doublons (menus répétés, boutons...)
            if len(l) >= 3 and l.lower() not in vues:
                vues.add(l.lower())
                utiles.append(l)
        return "\n".join(utiles)


def lire_html(html: str, url: str) -> tuple[Page, list[str]]:
    lecteur = _Lecteur()
    lecteur.feed(html)
    liens = []
    for href in lecteur.liens:
        lien = urldefrag(urljoin(url, href.strip()))[0]
        if lien.startswith(("http://", "https://")):
            liens.append(lien)
    titre = re.sub(r"\s+", " ", lecteur.titre).strip() or urlparse(url).path.strip("/") or urlparse(url).netloc
    return Page(url=url, titre=titre[:300], texte=lecteur.texte()), liens


def verifier_url(url: str) -> str:
    """Accepte « monsite.ma » ou « https://monsite.ma ». Refuse les adresses internes (sécurité)."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    hote = urlparse(url).hostname
    if not hote or "." not in hote:
        raise ValueError("Adresse de site invalide")
    try:
        adresses = {info[4][0] for info in socket.getaddrinfo(hote, None)}
    except socket.gaierror:
        raise ValueError(f"Site introuvable : {hote}")
    for a in adresses:
        ip = ipaddress.ip_address(a)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("Adresse interne refusée")
    return url


def _telecharger(client: httpx.Client, url: str) -> tuple[str, str] | None:
    """(html, url finale) ou None si ce n'est pas une page HTML lisible.
    Les redirections sont suivies à la main : chaque adresse est revérifiée, pour qu'un site ne puisse pas
    nous renvoyer vers une adresse interne (serveur, box, base de données...)."""
    for _ in range(5):
        try:
            url = verifier_url(url)
            with client.stream("GET", url) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
                    return None
                contenu = b""
                for morceau in r.iter_bytes():
                    contenu += morceau
                    if len(contenu) > MAX_OCTETS:       # page énorme : on arrête de lire
                        return None
                return contenu.decode(r.encoding or "utf-8", errors="replace"), url
        except (httpx.HTTPError, ValueError):
            return None
    return None


def _priorite(lien: str) -> int:
    chemin = urlparse(lien).path.lower()
    return 0 if any(m in chemin for m in MOTS_PRIORITAIRES) else 1 + chemin.count("/")


def explorer(url: str, max_pages: int = MAX_PAGES, telecharger=None) -> list[Page]:
    """Lit la page de départ puis les pages du même site, les plus utiles d'abord."""
    url = verifier_url(url)
    domaine = urlparse(url).netloc.removeprefix("www.")
    pages, vues = [], set()
    with httpx.Client(follow_redirects=False, timeout=10,
                      headers={"User-Agent": "Mozilla/5.0 (assistante-ia; lecture du site pour la FAQ)"}) as client:
        lire = telecharger or (lambda u: _telecharger(client, u))
        a_visiter = [url]
        while a_visiter and len(pages) < max_pages:
            lien = a_visiter.pop(0)
            if lien in vues:
                continue
            vues.add(lien)
            resultat = lire(lien)
            if resultat is None:
                continue
            html, finale = resultat
            page, liens = lire_html(html, finale)
            if len(page.texte) >= 30:
                pages.append(page)
            nouveaux = [l for l in liens if urlparse(l).netloc.removeprefix("www.") == domaine and l not in vues
                        and not re.search(r"\.(pdf|jpe?g|png|gif|webp|zip|mp4|css|js)(\?|$)", l, re.I)]
            a_visiter = sorted(set(a_visiter) | set(nouveaux), key=_priorite)
    return pages
