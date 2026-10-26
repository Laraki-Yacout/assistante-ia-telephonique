"""Appel depuis le navigateur : le micro et les haut-parleurs du visiteur remplacent le téléphone.

Le navigateur envoie sa voix en PCM 16 bits, 16 kHz, mono (messages binaires d'environ 20 ms)
et reçoit la voix de l'IA dans le même format. Des messages JSON informent la page en direct :
  {"type": "texte", "role": "ia"|"appelant", "texte": "..."}   transcription
  {"type": "parle"|"ecoute"|"reflexion"}                       état de l'IA
  {"type": "stop"}                                             l'interlocuteur coupe la parole : vider l'audio
  {"type": "resume", "texte": "...", "duree": 42}              résumé de fin d'appel
  {"type": "fin"}                                              appel terminé
Le navigateur peut envoyer {"type": "raccrocher"}.
"""

import asyncio
import json

from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from .audiosocket import AUDIO, RACCROCHER

TAUX_WEB = 16000
DUREE_MORCEAU = 0.04          # envoie l'audio par morceaux de 40 ms
AVANCE = 0.15                 # garde 150 ms d'avance pour éviter les coupures


class ConnexionWeb:
    taux = TAUX_WEB
    attend_resume = True

    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.fermee = False

    async def lire(self) -> tuple[int, bytes]:
        while True:
            try:
                msg = await self.ws.receive()
            except (WebSocketDisconnect, RuntimeError):
                raise ConnectionError("navigateur déconnecté")
            if msg["type"] == "websocket.disconnect":
                raise ConnectionError("navigateur déconnecté")
            if msg.get("bytes"):
                return AUDIO, msg["bytes"]
            if msg.get("text"):
                try:
                    donnees = json.loads(msg["text"])
                except ValueError:
                    continue
                if donnees.get("type") == "raccrocher":
                    return RACCROCHER, b""

    async def envoyer_audio(self, pcm: bytes, arret: asyncio.Event | None = None):
        boucle = asyncio.get_running_loop()
        taille = int(self.taux * DUREE_MORCEAU) * 2
        prochain = boucle.time()
        for i in range(0, len(pcm), taille):
            if self.fermee or (arret and arret.is_set()):
                return
            try:
                await self.ws.send_bytes(pcm[i:i + taille])
            except Exception:
                self.fermee = True
                return
            prochain += DUREE_MORCEAU
            attente = prochain - boucle.time() - AVANCE
            if attente > 0:
                await asyncio.sleep(attente)

    async def notifier(self, evenement: dict):
        if self.fermee:
            return
        try:
            await self.ws.send_text(json.dumps(evenement, ensure_ascii=False))
        except Exception:
            self.fermee = True

    async def raccrocher(self):
        await self.notifier({"type": "fin"})
        await self.fermer()

    async def fermer(self):
        if self.fermee and self.ws.application_state == WebSocketState.DISCONNECTED:
            return
        self.fermee = True
        try:
            if self.ws.application_state != WebSocketState.DISCONNECTED:
                await self.ws.close()
        except Exception:
            pass
