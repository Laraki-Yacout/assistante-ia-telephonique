"""Mots de passe (bcrypt) et jetons de connexion (JWT)."""

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import reglages
from .database import get_db
from .models import Client

_bearer = HTTPBearer(auto_error=False)


def _octets(mot_de_passe: str) -> bytes:
    return mot_de_passe.encode()[:72]          # bcrypt ne prend en compte que les 72 premiers octets


def hasher(mot_de_passe: str) -> str:
    return bcrypt.hashpw(_octets(mot_de_passe), bcrypt.gensalt()).decode()


def verifier(mot_de_passe: str, hash_: str) -> bool:
    try:
        return bcrypt.checkpw(_octets(mot_de_passe), hash_.encode())
    except ValueError:
        return False


def creer_jeton(sujet: str, role: str) -> str:
    expiration = datetime.now(timezone.utc) + timedelta(hours=reglages.duree_token_heures)
    return jwt.encode({"sub": sujet, "role": role, "exp": expiration}, reglages.cle_secrete, algorithm="HS256")


def _lire_jeton(cred: HTTPAuthorizationCredentials | None) -> dict:
    if cred is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Connexion requise")
    try:
        return jwt.decode(cred.credentials, reglages.cle_secrete, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expirée, reconnecte-toi")


def decoder_jeton(jeton: str) -> dict | None:
    """Lit un jeton de connexion (ou None s'il est invalide ou expiré)."""
    try:
        return jwt.decode(jeton, reglages.cle_secrete, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def exiger_admin(cred=Depends(_bearer)) -> dict:
    donnees = _lire_jeton(cred)
    if donnees.get("role") != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé à l'administrateur")
    return donnees


def client_connecte(cred=Depends(_bearer), db: Session = Depends(get_db)) -> Client:
    donnees = _lire_jeton(cred)
    if donnees.get("role") != "client":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux clients")
    client = db.get(Client, int(donnees["sub"]))
    if client is None or not client.actif:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Compte désactivé")
    return client
