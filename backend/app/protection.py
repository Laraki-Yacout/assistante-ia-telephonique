"""Protections communes : vraie adresse IP du visiteur, limites de fréquence, en-têtes de sécurité."""

import time
from collections import defaultdict, deque

LOCALES = {"127.0.0.1", "::1", "localhost", "testclient"}
# En-têtes ajoutés par un tunnel ou un proxy devant la plateforme (Cloudflare, nginx...)
EN_TETES_PROXY = ("cf-connecting-ip", "x-real-ip", "x-forwarded-for")


def ip_client(connexion) -> str:
    """Adresse du visiteur (Request ou WebSocket).
    Derrière un tunnel (mettre_en_ligne.bat) toutes les requêtes arrivent de 127.0.0.1 : on lit alors l'en-tête
    du tunnel. On ne le croit que si la requête vient de la machine elle-même, sinon il serait falsifiable."""
    hote = connexion.client.host if connexion.client else "?"
    if hote in LOCALES:
        for nom in EN_TETES_PROXY:
            valeur = connexion.headers.get(nom)
            if valeur:
                return valeur.split(",")[0].strip()
    return hote


def vient_de_cette_machine(connexion) -> bool:
    """Vrai seulement pour une requête locale qui ne passe pas par un tunnel ou un proxy."""
    hote = connexion.client.host if connexion.client else "?"
    return hote in LOCALES and not any(connexion.headers.get(n) for n in EN_TETES_PROXY)


class Limiteur:
    """Au plus `maximum` événements par `fenetre` secondes et par clé (adresse IP, e-mail...)."""

    def __init__(self, maximum: int, fenetre: float):
        self.maximum, self.fenetre = maximum, fenetre
        self._evenements: dict[str, deque] = defaultdict(deque)

    def _nettoyer(self, cle: str) -> deque:
        maintenant, file = time.monotonic(), self._evenements[cle]
        while file and maintenant - file[0] >= self.fenetre:
            file.popleft()
        if len(self._evenements) > 10_000:              # mémoire bornée même en cas d'attaque
            for k in [k for k, f in self._evenements.items() if not f][:5_000]:
                del self._evenements[k]
        return file

    def atteint(self, cle: str) -> bool:
        return len(self._nettoyer(cle)) >= self.maximum

    def noter(self, cle: str):
        self._nettoyer(cle).append(time.monotonic())

    def vider(self):
        self._evenements.clear()


# Politique de sécurité du contenu : pas de script ni de ressource venant d'un autre site,
# pas d'affichage de la plateforme dans le cadre d'un autre site (clickjacking).
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' blob:; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; media-src 'self' data: blob:; connect-src 'self'; font-src 'self' data:; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")

EN_TETES_SECURITE = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
}
