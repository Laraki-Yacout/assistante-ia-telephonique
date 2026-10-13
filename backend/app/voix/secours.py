"""Cerveau de secours : si le cerveau principal ne répond pas (limite gratuite atteinte,
panne, pas de réseau...), la conversation continue avec le second, sans coupure."""

import logging
from typing import AsyncIterator

log = logging.getLogger("voix")


class LLMAvecSecours:
    def __init__(self, principal, secours):
        self.principal = principal
        self.secours = secours

    async def flux(self, messages: list[dict]) -> AsyncIterator[str]:
        commence = False
        try:
            async for morceau in self.principal.flux(messages):
                commence = True
                yield morceau
            return
        except Exception as e:
            if commence:          # la réponse avait déjà commencé : on ne peut plus changer
                raise
            log.warning("Cerveau principal indisponible (%s) : bascule sur le secours", e)
        async for morceau in self.secours.flux(messages):
            yield morceau

    async def completer(self, messages: list[dict]) -> str:
        try:
            return await self.principal.completer(messages)
        except Exception as e:
            log.warning("Cerveau principal indisponible (%s) : bascule sur le secours", e)
            return await self.secours.completer(messages)

    def rechauffer(self):
        for moteur in (self.principal, self.secours):
            if hasattr(moteur, "rechauffer"):
                moteur.rechauffer()
