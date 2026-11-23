"""
Simule des appels téléphoniques SANS Asterisk : ton micro et tes haut-parleurs
remplacent le téléphone. Il fait exactement ce que ferait Asterisk.

    pip install sounddevice numpy
    python simuler_appel.py 212522000000    tu appelles un client -> l'IA répond
    python simuler_appel.py --recevoir      l'IA t'appelle (appels sortants)
                                            (nécessite LANCEUR_SORTANT=simulateur)

Options : --api http://localhost:8000  --audiosocket localhost:9092  --cle <CLE_INTERNE>
Utilise un casque, sinon l'IA risque de s'entendre elle-même.
"""

import argparse
import asyncio
import json
import queue
import urllib.parse
import urllib.request
import uuid

import numpy as np
import sounddevice as sd

TAUX, TRAME = 8000, 160          # 8 kHz, 20 ms
AUDIO, IDENTIFIANT, RACCROCHER = 0x10, 0x01, 0x00


def message(type_, contenu=b""):
    return bytes([type_]) + len(contenu).to_bytes(2, "big") + contenu


async def appeler(args):
    """Appel REÇU : tu appelles le numéro d'un client."""
    url = f"{args.api}/interne/preparer-appel?" + urllib.parse.urlencode(
        {"numero": args.numero, "appelant": "simulateur", "cle": args.cle})
    id_appel = urllib.request.urlopen(url).read().decode().strip()
    if len(id_appel) != 36:
        print(f"Réponse de la plateforme : {id_appel} (numéro inconnu, client suspendu ou en mode « appels » ?)")
        return
    await brancher(id_appel, args)


async def recevoir(args):
    """Appels SORTANTS : tu joues le rôle des contacts que l'IA appelle."""
    print("En attente des appels de l'IA (démarre les appels dans l'onglet « Contacts à appeler »)...")
    url = f"{args.api}/interne/appels-sortants?" + urllib.parse.urlencode({"cle": args.cle})
    while True:
        with urllib.request.urlopen(url) as rep:
            corps = rep.read()
        if rep.status == 200 and corps:
            appel = json.loads(corps)
            print(f"\n☎️  L'IA appelle le {appel['numero']}... tu décroches.")
            await brancher(appel["uuid"], args)
            print("\nEn attente du prochain appel...")
        await asyncio.sleep(2)


async def brancher(id_appel, args):
    hote, port = args.audiosocket.split(":")
    reader, writer = await asyncio.open_connection(hote, int(port))
    writer.write(message(IDENTIFIANT, uuid.UUID(id_appel).bytes))
    await writer.drain()
    print("📞 Appel connecté. Parle dans le micro. Ctrl+C pour raccrocher.")

    a_jouer: queue.Queue = queue.Queue()
    micro: asyncio.Queue = asyncio.Queue()
    boucle = asyncio.get_running_loop()
    tampon = np.zeros(0, dtype=np.int16)

    def sortie(outdata, frames, temps, statut):
        nonlocal tampon
        while len(tampon) < frames and not a_jouer.empty():
            tampon = np.concatenate([tampon, a_jouer.get_nowait()])
        n = min(frames, len(tampon))
        outdata[:n, 0] = tampon[:n]
        outdata[n:, 0] = 0
        tampon = tampon[n:]

    def entree(indata, frames, temps, statut):
        boucle.call_soon_threadsafe(micro.put_nowait, indata[:, 0].copy())

    async def envoyer_micro():
        while True:
            bloc = await micro.get()
            writer.write(message(AUDIO, bloc.astype("<i2").tobytes()))
            await writer.drain()

    async def recevoir():
        while True:
            entete = await reader.readexactly(3)
            n = int.from_bytes(entete[1:3], "big")
            contenu = await reader.readexactly(n) if n else b""
            if entete[0] == AUDIO:
                a_jouer.put(np.frombuffer(contenu, dtype="<i2"))
            elif entete[0] == RACCROCHER:
                print("📞 L'IA a raccroché.")
                return

    with sd.InputStream(samplerate=TAUX, channels=1, dtype="int16", blocksize=TRAME, callback=entree), \
         sd.OutputStream(samplerate=TAUX, channels=1, dtype="int16", blocksize=TRAME, callback=sortie):
        tache_micro = asyncio.create_task(envoyer_micro())
        try:
            await recevoir()
            await asyncio.sleep(1)   # laisser finir la dernière phrase
        except (asyncio.IncompleteReadError, ConnectionError):
            print("📞 Connexion fermée.")
        finally:
            tache_micro.cancel()
            try:
                writer.write(message(RACCROCHER))
                await writer.drain()
                writer.close()
            except ConnectionError:
                pass


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("numero", nargs="?", help="numéro du client à appeler (appel reçu par l'IA)")
    p.add_argument("--recevoir", action="store_true", help="recevoir les appels passés par l'IA (appels sortants)")
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--audiosocket", default="localhost:9092")
    p.add_argument("--cle", default="cle-partagee-avec-asterisk", help="CLE_INTERNE du fichier .env")
    arguments = p.parse_args()
    if not arguments.recevoir and not arguments.numero:
        p.error("donne un numéro à appeler, ou --recevoir")
    try:
        asyncio.run(recevoir(arguments) if arguments.recevoir else appeler(arguments))
    except KeyboardInterrupt:
        print("\nRaccroché.")
