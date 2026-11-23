"""
Écoute et compare les voix françaises gratuites (Piper) pour choisir la plus chaleureuse.

    (dans le venv du backend)
    python comparer_voix.py

Chaque voix est jouée deux fois : réglage « normal » puis « chaleureux » (plus posé, plus vivant),
avec la qualité d'un vrai téléphone. Les fichiers sont aussi enregistrés dans echantillons_voix/.
À la fin, le script affiche les lignes à copier dans ton fichier .env.

Options : --phrase "ton texte"   --hifi (qualité normale au lieu de téléphone)   --sans-lecture
"""

import argparse
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

try:
    from piper_tts import PiperVoice, SynthesisConfig
except ImportError:
    from piper import PiperVoice, SynthesisConfig

DOSSIER_VOIX = Path(__file__).resolve().parent.parent / "backend" / "voices"
DOSSIER_SORTIE = Path(__file__).resolve().parent / "echantillons_voix"

# (fichier de voix, locuteurs à essayer : None = voix unique)
VOIX = [
    ("fr_FR-siwis-medium", [None]),
    ("fr_FR-upmc-medium", "tous"),
    ("fr_FR-tom-medium", [None]),
    ("fr_FR-gilles-low", [None]),
    ("fr_FR-mls-medium", [0, 3, 7, 12]),
]

REGLAGES = {
    "normal": dict(vitesse=1.0, expressivite=0.667, variation=0.8),
    "chaleureux": dict(vitesse=1.1, expressivite=0.8, variation=0.9),
}

PHRASE = ("Bonjour, ici Sara, du cabinet dentaire. Je vous appelle pour confirmer votre rendez-vous "
          "de mardi à quatorze heures trente. Est-ce que cela vous convient toujours ?")


def telecharger(nom):
    if not (DOSSIER_VOIX / f"{nom}.onnx").exists():
        print(f"  Téléchargement de {nom}...")
        subprocess.run([sys.executable, "-m", "piper.download_voices", nom, "--download-dir", str(DOSSIER_VOIX)],
                       check=True)


def qualite_telephone(audio, taux):
    """Simule une ligne téléphonique (8 kHz), comme ce qu'entendra l'appelant."""
    n = int(len(audio) * 8000 / taux)
    lisse = np.convolve(audio, np.ones(3) / 3, mode="same")
    bas = np.interp(np.linspace(0, len(audio), n, endpoint=False), np.arange(len(audio)), lisse)
    return np.interp(np.linspace(0, n, len(audio), endpoint=False), np.arange(n), bas).astype(np.float32)


def enregistrer(chemin, audio, taux):
    with wave.open(str(chemin), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(taux)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--phrase", default=PHRASE)
    p.add_argument("--hifi", action="store_true", help="qualité normale (pas téléphone)")
    p.add_argument("--sans-lecture", action="store_true", help="enregistre seulement les fichiers")
    args = p.parse_args()

    DOSSIER_VOIX.mkdir(exist_ok=True)
    DOSSIER_SORTIE.mkdir(exist_ok=True)
    if not args.sans_lecture:
        import sounddevice as sd

    essais = []
    for nom, locuteurs in VOIX:
        try:
            telecharger(nom)
            voix = PiperVoice.load(str(DOSSIER_VOIX / f"{nom}.onnx"))
        except Exception as e:
            print(f"  ⚠️ {nom} indisponible : {e}")
            continue
        noms_locuteurs = {v: k for k, v in (voix.config.speaker_id_map or {}).items()}
        if locuteurs == "tous":
            locuteurs = sorted(noms_locuteurs) or [None]

        for locuteur in locuteurs:
            for nom_reglage, r in REGLAGES.items():
                numero = len(essais) + 1
                etiquette = nom.split("-")[1] + (f" / {noms_locuteurs.get(locuteur, locuteur)}" if locuteur is not None else "")
                config = SynthesisConfig(speaker_id=locuteur, length_scale=r["vitesse"],
                                         noise_scale=r["expressivite"], noise_w_scale=r["variation"])
                morceaux = list(voix.synthesize(args.phrase, syn_config=config))
                taux = morceaux[0].sample_rate
                audio = np.concatenate([m.audio_float_array for m in morceaux])
                if not args.hifi:
                    audio = qualite_telephone(audio, taux)
                fichier = DOSSIER_SORTIE / f"{numero:02d}_{etiquette.replace(' / ', '_')}_{nom_reglage}.wav"
                enregistrer(fichier, audio, taux)
                essais.append((numero, etiquette, nom_reglage, nom, locuteur, r))

                print(f"\n▶ {numero:2d}. {etiquette}  —  {nom_reglage}")
                if not args.sans_lecture:
                    sd.play(audio, taux)
                    sd.wait()

    print("\n" + "=" * 60)
    print("Quel numéro préfères-tu ? Copie ses lignes dans ton fichier .env, puis relance le serveur.\n")
    for numero, etiquette, nom_reglage, nom, locuteur, r in essais:
        lignes = [f"VOIX_PIPER=voices/{nom}.onnx"]
        if locuteur is not None:
            lignes.append(f"VOIX_LOCUTEUR={locuteur}")
        lignes += [f"VOIX_VITESSE={r['vitesse']}", f"VOIX_EXPRESSIVITE={r['expressivite']}",
                   f"VOIX_VARIATION={r['variation']}"]
        print(f"{numero:2d}. {etiquette} ({nom_reglage})")
        print("    " + "\n    ".join(lignes))
    print(f"\nLes fichiers audio sont dans : {DOSSIER_SORTIE}")


if __name__ == "__main__":
    main()
