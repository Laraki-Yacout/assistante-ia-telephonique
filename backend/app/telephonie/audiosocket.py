"""Protocole AudioSocket d'Asterisk.

Chaque message = 1 octet de type + 2 octets de longueur (big-endian) + contenu.
  0x00 raccrocher | 0x01 identifiant (UUID, 16 octets) | 0x03 touche DTMF
  0x10 audio (PCM 16 bits, 8 kHz, mono) | 0xFF erreur
"""

import asyncio
import uuid as uuid_mod

from .audio import DUREE_TRAME, OCTETS_TRAME, TAUX_TELEPHONE

RACCROCHER, IDENTIFIANT, DTMF, AUDIO, ERREUR = 0x00, 0x01, 0x03, 0x10, 0xFF


def construire(type_: int, contenu: bytes = b"") -> bytes:
    return bytes([type_]) + len(contenu).to_bytes(2, "big") + contenu


async def lire(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    entete = await reader.readexactly(3)
    longueur = int.from_bytes(entete[1:3], "big")
    contenu = await reader.readexactly(longueur) if longueur else b""
    return entete[0], contenu


def lire_uuid(contenu: bytes) -> str:
    return str(uuid_mod.UUID(bytes=contenu))


class ConnexionAudio:
    taux = TAUX_TELEPHONE

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader = reader
        self.writer = writer
        self.fermee = False

    async def lire(self) -> tuple[int, bytes]:
        return await lire(self.reader)

    async def envoyer_audio(self, pcm: bytes, arret: asyncio.Event | None = None):
        """Envoie l'audio en temps réel (une trame toutes les 20 ms)."""
        boucle = asyncio.get_running_loop()
        prochain = boucle.time()
        for i in range(0, len(pcm), OCTETS_TRAME):
            if self.fermee or (arret and arret.is_set()):
                return
            trame = pcm[i:i + OCTETS_TRAME].ljust(OCTETS_TRAME, b"\x00")
            try:
                self.writer.write(construire(AUDIO, trame))
                await self.writer.drain()
            except (ConnectionError, RuntimeError):
                self.fermee = True
                return
            prochain += DUREE_TRAME
            await asyncio.sleep(max(0.0, prochain - boucle.time()))

    async def raccrocher(self):
        if self.fermee:
            return
        try:
            self.writer.write(construire(RACCROCHER))
            await self.writer.drain()
        except (ConnectionError, RuntimeError):
            pass
        await self.fermer()

    async def fermer(self):
        self.fermee = True
        try:
            self.writer.close()
            await self.writer.wait_closed()
        except (ConnectionError, RuntimeError):
            pass
