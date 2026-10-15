"""Outils audio : conversion de formats et détection de la parole."""

import numpy as np

TAUX_TELEPHONE = 8000          # Asterisk AudioSocket : PCM 16 bits, 8 kHz, mono
DUREE_TRAME = 0.02             # 20 ms
OCTETS_TRAME = int(TAUX_TELEPHONE * DUREE_TRAME) * 2   # 320 octets


def pcm16_vers_float(donnees: bytes) -> np.ndarray:
    return np.frombuffer(donnees, dtype="<i2").astype(np.float32) / 32768.0


def float_vers_pcm16(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()


def reechantillonner(audio: np.ndarray, taux_source: int, taux_cible: int) -> np.ndarray:
    if taux_source == taux_cible or len(audio) == 0:
        return audio.astype(np.float32)
    n_cible = int(round(len(audio) * taux_cible / taux_source))
    if taux_cible < taux_source:
        # petit filtre passe-bas (moyenne glissante) pour limiter le crépitement
        k = max(1, int(round(taux_source / taux_cible)))
        audio = np.convolve(audio, np.ones(k) / k, mode="same")
    x_source = np.linspace(0, 1, len(audio), endpoint=False)
    x_cible = np.linspace(0, 1, n_cible, endpoint=False)
    return np.interp(x_cible, x_source, audio).astype(np.float32)


class DetecteurParole:
    """Détecte quand l'appelant commence et finit de parler (selon le volume).
    Le niveau de bruit de la ligne est appris automatiquement."""

    def __init__(self, silence_fin=0.8, duree_max=20.0, seuil_min=0.008, parole_min=0.25, taux=TAUX_TELEPHONE):
        self.taux = taux
        self.silence_fin = silence_fin
        self.duree_max = duree_max
        self.seuil_min = seuil_min
        self.parole_min = parole_min
        self.bruit: float | None = None
        self.reinitialiser()

    def reinitialiser(self):
        """Repart de zéro (garde le niveau de bruit appris)."""
        self.trames: list[np.ndarray] = []
        self.parle = False
        self.silence = 0.0
        self.duree = 0.0

    def ajouter(self, trame: np.ndarray) -> np.ndarray | None:
        """Ajoute un petit morceau d'audio (ex. 20 ms). Renvoie toute la phrase quand l'appelant a fini, sinon None."""
        d = len(trame) / self.taux
        volume = float(np.sqrt(np.mean(trame ** 2))) if len(trame) else 0.0
        # niveau de bruit : descend vite, monte très lentement (la parole ne le fausse pas)
        if self.bruit is None:
            self.bruit = min(volume, self.seuil_min)
        elif volume < self.bruit:
            self.bruit = 0.7 * self.bruit + 0.3 * volume
        else:
            self.bruit = 0.998 * self.bruit + 0.002 * volume
        seuil = max(self.bruit * 3, self.seuil_min)

        if volume > seuil:
            self.parle, self.silence = True, 0.0
        elif self.parle:
            self.silence += d

        if self.parle:
            self.trames.append(trame)
            self.duree += d
            if self.silence >= self.silence_fin or self.duree >= self.duree_max:
                phrase = np.concatenate(self.trames)
                assez_long = (self.duree - self.silence) >= self.parole_min
                self.reinitialiser()
                return phrase if assez_long else None
        return None
