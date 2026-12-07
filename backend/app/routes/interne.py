"""Routes appelées par Asterisk (ou par le simulateur), protégées par CLE_INTERNE.

/interne/preparer-appel   : début d'un appel REÇU. Asterisk envoie le numéro appelé,
                            on retrouve le client et on renvoie l'identifiant (UUID) de l'appel.
/interne/appels-sortants  : (simulateur uniquement) prochain appel SORTANT qui « sonne ».
"""

import hmac
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import cle_interne_par_defaut, reglages
from ..protection import vient_de_cette_machine
from ..conversation import normaliser_numero
from ..database import get_db
from ..models import Appel, Client
from ..telephonie import sortants

def _reseau_autorise(request: Request):
    """Tant que CLE_INTERNE a sa valeur d'exemple (connue de tous), ces routes ne répondent qu'à la machine
    elle-même : jamais à travers internet ou un tunnel."""
    if cle_interne_par_defaut() and not vient_de_cette_machine(request):
        raise HTTPException(403, "Clé interne invalide")


router = APIRouter(prefix="/interne", tags=["interne"], include_in_schema=False,
                   dependencies=[Depends(_reseau_autorise)])


def _verifier_cle(cle: str):
    if not hmac.compare_digest(cle.encode(), reglages.cle_interne.encode()):
        raise HTTPException(403, "Clé interne invalide")


@router.get("/preparer-appel", response_class=PlainTextResponse)
def preparer_appel(numero: str, cle: str, appelant: str = "", db: Session = Depends(get_db)):
    _verifier_cle(cle)
    client = db.scalar(select(Client).where(Client.numero_telephone == normaliser_numero(numero)))
    if client is None or not client.actif or not client.recoit:
        return "INCONNU"
    appel = Appel(uuid=str(uuid.uuid4()), client_id=client.id, direction="entrant",
                  numero_appelant=appelant or None)
    db.add(appel)
    db.commit()
    return appel.uuid


@router.get("/transfert", response_class=PlainTextResponse)
def numero_de_transfert(uuid: str, cle: str, db: Session = Depends(get_db)):
    """Appelée par Asterisk quand l'IA a fermé l'audio : numéro de l'humain à qui passer l'appel, ou vide."""
    _verifier_cle(cle)
    appel = db.scalar(select(Appel).where(Appel.uuid == uuid))
    return (appel.transfert_vers or "") if appel else ""


@router.get("/appels-sortants")
def prochain_appel_sortant(cle: str):
    _verifier_cle(cle)
    lanceur = sortants.lanceur()
    if not isinstance(lanceur, sortants.LanceurSimulateur):
        raise HTTPException(400, "Disponible seulement avec LANCEUR_SORTANT=simulateur")
    suivant = lanceur.prendre()
    if suivant is None:
        return Response(status_code=204)
    return {"uuid": suivant[0], "numero": suivant[1]}
