"""Tests de la plateforme avec des moteurs d'IA simulés (pas besoin de modèles).

    cd backend
    pip install pytest httpx
    python -m pytest -q
"""

import asyncio
import os
import tempfile
import uuid

import numpy as np

_bdd = tempfile.mkdtemp()
os.environ.update({
    "DATABASE_URL": f"sqlite:///{_bdd}/test.db",
    "PRECHARGER_MODELES": "false",
    "PLANIFICATEUR_ACTIF": "false",      # on le déclenche à la main dans les tests
    "LANCEUR_SORTANT": "simulateur",
    "AUDIOSOCKET_PORT": "19092",
    "CLE_INTERNE": "cle-test",
    "ADMIN_EMAIL": "admin@test.ma",
    "ADMIN_MOT_DE_PASSE": "admin-test",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocale  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Appel, Client  # noqa: E402
from app.telephonie.audiosocket import AUDIO, IDENTIFIANT, RACCROCHER, construire, lire  # noqa: E402
from app.voix import fabrique  # noqa: E402


# ------------------------------------------------------------ moteurs simulés
class FauxSTT:
    contextes = []

    def transcrire(self, audio, contexte=""):
        assert audio.dtype == np.float32 and len(audio) > 0
        self.contextes.append(contexte)
        return "Bonjour, je voudrais un rendez-vous lundi."


class FauxLLM:
    reponse = "Très bien, c'est noté pour lundi. Merci et au revoir ! [FIN]"

    async def flux(self, messages):
        for i in range(0, len(self.reponse), 5):
            yield self.reponse[i:i + 5]

    async def completer(self, messages):
        if "Résume" in messages[0]["content"]:
            return "Un client veut un rendez-vous lundi."
        return self.reponse


class FauxTTS:
    voix_utilisees = []

    def synthetiser(self, texte, voix=None):
        self.voix_utilisees.append(voix)
        duree = 2.0 if "longue" in texte else 0.2
        t = np.arange(int(22050 * duree)) / 22050
        return (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32), 22050

    def voix_disponibles(self):
        return [("fr-FR-DeniseNeural", "Denise"), ("fr-FR-HenriNeural", "Henri")]


fabrique.definir(FauxSTT(), FauxLLM(), FauxTTS())


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        yield c


def entete(token):
    return {"Authorization": f"Bearer {token}"}


def connecter(api, email, mdp):
    r = api.post("/api/auth/connexion", json={"email": email, "mot_de_passe": mdp})
    assert r.status_code == 200, r.text
    return r.json()["token"]


# ------------------------------------------------------------ API
def test_admin_et_clients(api):
    assert api.get("/api/sante").json() == {"statut": "ok"}
    assert api.post("/api/auth/connexion", json={"email": "admin@test.ma", "mot_de_passe": "faux"}).status_code == 401
    admin = connecter(api, "admin@test.ma", "admin-test")

    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Cabinet Dentaire Atlas", "email": "Atlas@test.ma", "mot_de_passe": "secret1",
        "numero_telephone": "+212 522-000-000"})
    assert r.status_code == 201, r.text
    assert r.json()["numero_telephone"] == "212522000000"

    doublon = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "X", "email": "atlas@test.ma", "mot_de_passe": "secret1"})
    assert doublon.status_code == 409

    api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Restaurant Riad", "email": "riad@test.ma", "mot_de_passe": "secret2",
        "numero_telephone": "212522111111"})
    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Agence Immo", "email": "immo@test.ma", "mot_de_passe": "secret3",
        "numero_telephone": "212522222222", "mode": "appels"})
    assert r.json()["mode"] == "appels"
    assert len(api.get("/api/admin/clients", headers=entete(admin)).json()) == 3
    assert api.get("/").status_code == 200   # tableau de bord servi


def test_espace_client(api):
    token = connecter(api, "atlas@test.ma", "secret1")
    assert api.get("/api/admin/clients", headers=entete(token)).status_code == 403
    assert api.get("/api/moi", headers=entete(token)).json()["nom"] == "Cabinet Dentaire Atlas"

    r = api.put("/api/moi/scenario", headers=entete(token), json={
        "scenario": "Tu es Sara, assistante du cabinet dentaire Atlas.", "premiere_phrase": "Cabinet Atlas, bonjour !",
        "vocabulaire": "Docteur Bennani, Maarif", "voix": "fr-FR-HenriNeural"})
    assert r.status_code == 200 and r.json()["premiere_phrase"] == "Cabinet Atlas, bonjour !"
    assert r.json()["vocabulaire"] == "Docteur Bennani, Maarif"
    assert [v["id"] for v in api.get("/api/moi/voix", headers=entete(token)).json()] == \
        ["fr-FR-DeniseNeural", "fr-FR-HenriNeural"]
    r = api.post("/api/moi/voix/apercu", headers=entete(token), json={"voix": "fr-FR-HenriNeural"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"

    r = api.post("/api/moi/tester", headers=entete(token), json={"historique": [], "message": "Bonjour"})
    assert r.status_code == 200
    assert r.json() == {"reponse": "Très bien, c'est noté pour lundi. Merci et au revoir !", "fin": True, "action": None}


def test_preparer_appel(api):
    assert api.get("/interne/preparer-appel", params={"numero": "212522000000", "cle": "mauvaise"}).status_code == 403
    assert api.get("/interne/preparer-appel", params={"numero": "999", "cle": "cle-test"}).text == "INCONNU"
    r = api.get("/interne/preparer-appel", params={"numero": "212522000000", "appelant": "0611", "cle": "cle-test"})
    assert len(r.text) == 36


# ------------------------------------------------------------ appel complet (faux Asterisk)
async def faux_asterisk(id_appel):
    reader, writer = await asyncio.open_connection("127.0.0.1", 19092)
    writer.write(construire(IDENTIFIANT, uuid.UUID(id_appel).bytes))
    await writer.drain()

    async def recevoir(n_trames):
        recu = 0
        while recu < n_trames:
            type_, contenu = await asyncio.wait_for(lire(reader), 5)
            if type_ == RACCROCHER:
                return recu, True
            assert type_ == AUDIO and len(contenu) == 320
            recu += 1
        return recu, False

    accueil, _ = await recevoir(10)          # l'IA dit la première phrase (0,2 s = 10 trames)
    assert accueil == 10
    await asyncio.sleep(0.1)

    t = np.arange(160) / 8000
    parole = (0.3 * np.sin(2 * np.pi * 300 * t) * 32767).astype("<i2").tobytes()
    silence = np.zeros(160, dtype="<i2").tobytes()
    for _ in range(30):                       # 0,6 s de « parole »
        writer.write(construire(AUDIO, parole))
    for _ in range(50):                       # 1 s de silence -> fin de phrase
        writer.write(construire(AUDIO, silence))
    await writer.drain()

    trames, raccroche = await recevoir(10_000)  # la réponse de l'IA, puis elle raccroche
    writer.close()
    return trames, raccroche


def test_appel_complet(api):
    id_appel = api.get("/interne/preparer-appel",
                       params={"numero": "212522000000", "appelant": "0612345678", "cle": "cle-test"}).text
    trames, raccroche = asyncio.run(faux_asterisk(id_appel))
    assert raccroche, "l'IA aurait dû raccrocher après [FIN]"
    assert trames == 20                       # 2 phrases x 0,2 s

    import time
    for _ in range(50):                       # attendre l'enregistrement final
        with SessionLocale() as db:
            appel = db.query(Appel).filter_by(uuid=id_appel).one()
            if appel.statut == "termine":
                break
        time.sleep(0.05)
    assert appel.statut == "termine"
    assert appel.resume == "Un client veut un rendez-vous lundi."
    assert FauxSTT.contextes[-1] == "Docteur Bennani, Maarif"   # vocabulaire transmis à la reconnaissance vocale
    assert FauxTTS.voix_utilisees[-1] == "fr-FR-HenriNeural"      # voix choisie par le client

    token = connecter(api, "atlas@test.ma", "secret1")
    appels = api.get("/api/moi/appels", headers=entete(token)).json()
    detail = api.get(f"/api/moi/appels/{appels[0]['id']}", headers=entete(token)).json()
    assert [m["role"] for m in detail["messages"]] == ["ia", "appelant", "ia"]
    assert detail["messages"][0]["texte"] == "Cabinet Atlas, bonjour !"
    assert detail["messages"][2]["texte"] == "Très bien, c'est noté pour lundi. Merci et au revoir !"

    stats = api.get("/api/moi/statistiques", headers=entete(token)).json()
    assert stats["nombre_appels"] == 1 and stats["appels_aujourdhui"] == 1

    # un autre client ne voit pas cet appel
    autre = connecter(api, "riad@test.ma", "secret2")
    assert api.get(f"/api/moi/appels/{appels[0]['id']}", headers=entete(autre)).status_code == 404
    assert api.get("/api/moi/appels", headers=entete(autre)).json() == []


def test_client_suspendu(api):
    admin = connecter(api, "admin@test.ma", "admin-test")
    clients = api.get("/api/admin/clients", headers=entete(admin)).json()
    riad = next(c for c in clients if c["email"] == "riad@test.ma")
    api.patch(f"/api/admin/clients/{riad['id']}", headers=entete(admin), json={"actif": False})
    assert api.get("/interne/preparer-appel", params={"numero": "212522111111", "cle": "cle-test"}).text == "INCONNU"
    assert api.post("/api/auth/connexion", json={"email": "riad@test.ma", "mot_de_passe": "secret2"}).status_code == 403
