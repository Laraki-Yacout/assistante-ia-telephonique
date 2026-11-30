"""Espace administrateur : gérer les entreprises clientes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..conversation import normaliser_numero
from ..database import get_db
from ..models import Client
from ..schemas import ClientCreation, ClientModif, ClientSortie, Jeton
from ..securite import creer_jeton, exiger_admin, hasher

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(exiger_admin)])


@router.get("/clients", response_model=list[ClientSortie])
def lister(db: Session = Depends(get_db)):
    return db.scalars(select(Client).order_by(Client.id)).all()


@router.post("/clients", response_model=ClientSortie, status_code=201)
def creer(donnees: ClientCreation, db: Session = Depends(get_db)):
    client = Client(
        nom=donnees.nom.strip(),
        email=donnees.email.strip().lower(),
        mot_de_passe_hash=hasher(donnees.mot_de_passe),
        numero_telephone=normaliser_numero(donnees.numero_telephone),
        mode=donnees.mode,
    )
    db.add(client)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Cet email ou ce numéro est déjà utilisé")
    return client


@router.patch("/clients/{client_id}", response_model=ClientSortie)
def modifier(client_id: int, donnees: ClientModif, db: Session = Depends(get_db)):
    client = db.get(Client, client_id)
    if client is None:
        raise HTTPException(404, "Client introuvable")
    champs = donnees.model_dump(exclude_unset=True)
    if "mot_de_passe" in champs:
        client.mot_de_passe_hash = hasher(champs.pop("mot_de_passe"))
    if "numero_telephone" in champs:
        champs["numero_telephone"] = normaliser_numero(champs["numero_telephone"])
    for cle, valeur in champs.items():
        setattr(client, cle, valeur)
    if not client.appelle:
        client.campagne_active = False
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Ce numéro est déjà utilisé par un autre client")
    return client


@router.post("/clients/{client_id}/ouvrir", response_model=Jeton)
def ouvrir_espace(client_id: int, db: Session = Depends(get_db)):
    """L'administrateur entre dans l'espace d'un client (pour l'aider ou faire une démo), sans son mot de passe."""
    client = db.get(Client, client_id)
    if client is None:
        raise HTTPException(404, "Client introuvable")
    return Jeton(token=creer_jeton(str(client.id), "client"), role="client")


@router.delete("/clients/{client_id}", status_code=204)
def supprimer(client_id: int, db: Session = Depends(get_db)):
    client = db.get(Client, client_id)
    if client is None:
        raise HTTPException(404, "Client introuvable")
    db.delete(client)
    db.commit()
