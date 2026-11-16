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


# ------------------------------------------------------------ modes et appels sortants
def test_modes(api):
    atlas = connecter(api, "atlas@test.ma", "secret1")      # mode réception
    assert api.get("/api/moi/contacts", headers=entete(atlas)).status_code == 403
    assert api.put("/api/moi/campagne", headers=entete(atlas), json={"active": True}).status_code == 403
    # un client en mode « appels » ne reçoit pas d'appels
    assert api.get("/interne/preparer-appel", params={"numero": "212522222222", "cle": "cle-test"}).text == "INCONNU"


def test_appels_sortants(api):
    from app.config import reglages
    from app.models import Contact
    from app.telephonie import sortants

    immo = connecter(api, "immo@test.ma", "secret3")
    r = api.put("/api/moi/scenario", headers=entete(immo), json={
        "scenario_sortant": "Tu appelles pour confirmer une visite d'appartement.",
        "premiere_phrase_sortante": "Bonjour {nom}, ici l'Agence Immo."})
    assert r.status_code == 200
    r = api.post("/api/moi/contacts", headers=entete(immo), json=[
        {"nom": "Karim", "numero": "06 12 34 56 78"}, {"nom": "Salma", "numero": "0698765432"},
        {"nom": "Vide", "numero": "abc"}])
    assert r.status_code == 201 and [c["numero"] for c in r.json()] == ["0612345678", "0698765432"]

    # campagne en pause -> personne n'est appelé
    assert asyncio.run(sortants.tour()) == 0
    assert api.put("/api/moi/campagne", headers=entete(immo), json={"heure_debut": 10, "heure_fin": 9}).status_code == 400
    r = api.put("/api/moi/campagne", headers=entete(immo), json={"active": True, "heure_debut": 0, "heure_fin": 24})
    assert r.json()["campagne_active"] is True

    # 2 appels simultanés max
    assert asyncio.run(sortants.tour()) == 2
    assert asyncio.run(sortants.tour()) == 0

    # Karim décroche (le simulateur prend les appels dans l'ordre)
    suivant = api.get("/interne/appels-sortants", params={"cle": "cle-test"}).json()
    assert suivant["numero"] == "0612345678"
    trames, raccroche = asyncio.run(faux_asterisk(suivant["uuid"]))
    assert raccroche and trames == 20

    # Salma ne répond pas : on fait comme si la sonnerie avait duré trop longtemps
    api.get("/interne/appels-sortants", params={"cle": "cle-test"})
    assert api.get("/interne/appels-sortants", params={"cle": "cle-test"}).status_code == 204
    ancien = reglages.delai_sonnerie
    reglages.delai_sonnerie = -10
    try:
        asyncio.run(sortants.tour())
    finally:
        reglages.delai_sonnerie = ancien

    import time
    for _ in range(50):
        with SessionLocale() as db:
            statuts = {c.nom: (c.statut, c.tentatives) for c in db.query(Contact).all()}
        if statuts["Karim"][0] == "termine":
            break
        time.sleep(0.05)
    assert statuts == {"Karim": ("termine", 1), "Salma": ("sans_reponse", 1)}

    appels = api.get("/api/moi/appels", headers=entete(immo)).json()
    assert {a["statut"] for a in appels} == {"termine", "sans_reponse"}
    assert all(a["direction"] == "sortant" for a in appels)
    karim = next(a for a in appels if a["statut"] == "termine")
    detail = api.get(f"/api/moi/appels/{karim['id']}", headers=entete(immo)).json()
    assert detail["messages"][0]["texte"] == "Bonjour Karim, ici l'Agence Immo."

    stats = api.get("/api/moi/statistiques", headers=entete(immo)).json()
    assert stats["appels_emis"] == 1 and stats["appels_recus"] == 0 and stats["contacts_restants"] == 1

    # Salma ne sera rappelée qu'après le délai entre deux tentatives
    assert asyncio.run(sortants.tour()) == 0

    # le testeur fonctionne aussi pour le scénario sortant
    r = api.post("/api/moi/tester", headers=entete(immo), json={"type": "sortant", "message": "Oui c'est moi"})
    assert r.status_code == 200 and r.json()["fin"] is True


def test_couper_la_parole(api):
    """L'appelant parle pendant que l'IA parle : elle se tait et l'écoute."""
    admin = connecter(api, "admin@test.ma", "admin-test")
    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Bavarde", "email": "bavarde@test.ma", "mot_de_passe": "secret4", "numero_telephone": "212522333333"})
    api.patch(f"/api/admin/clients/{r.json()['id']}", headers=entete(admin),
              json={"premiere_phrase": "Bonjour, ceci est une phrase longue."})
    id_appel = api.get("/interne/preparer-appel", params={"numero": "212522333333", "cle": "cle-test"}).text

    async def appel():
        reader, writer = await asyncio.open_connection("127.0.0.1", 19092)
        writer.write(construire(IDENTIFIANT, uuid.UUID(id_appel).bytes))
        await writer.drain()
        recues = 0
        while recues < 10:                      # l'IA commence sa longue phrase (2 s)
            type_, _ = await asyncio.wait_for(lire(reader), 5)
            recues += 1
        t = np.arange(160) / 8000
        parole = (0.3 * np.sin(2 * np.pi * 300 * t) * 32767).astype("<i2").tobytes()
        for _ in range(30):                     # la personne parle par-dessus
            writer.write(construire(AUDIO, parole))
        for _ in range(50):
            writer.write(construire(AUDIO, np.zeros(160, dtype="<i2").tobytes()))
        await writer.drain()
        while True:
            type_, _ = await asyncio.wait_for(lire(reader), 5)
            if type_ == RACCROCHER:
                break
            recues += 1
        writer.close()
        return recues

    recues = asyncio.run(appel())
    assert recues < 100, f"l'IA aurait dû s'arrêter avant la fin de sa phrase ({recues} trames)"

    import time
    for _ in range(50):
        with SessionLocale() as db:
            a = db.query(Appel).filter_by(uuid=id_appel).one()
            if a.statut == "termine":
                break
        time.sleep(0.05)
    with SessionLocale() as db:
        a = db.query(Appel).filter_by(uuid=id_appel).one()
        messages = [(m.role, m.texte) for m in a.messages]
    assert messages[0] == ("ia", "Bonjour, ceci est une phrase longue.")
    assert messages[1][0] == "appelant" and messages[2][0] == "ia"


# ------------------------------------------------------------ appel depuis le navigateur
def _parole_16k(duree, volume):
    t = np.arange(int(16000 * duree)) / 16000
    return (volume * np.sin(2 * np.pi * 300 * t) * 32767).astype("<i2").tobytes()


def test_appel_navigateur(api):
    import json
    admin = connecter(api, "admin@test.ma", "admin-test")
    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Démo Web", "email": "web@test.ma", "mot_de_passe": "secret5"})
    client_id = r.json()["id"]

    # pas encore en démo publique : refusé sans jeton
    with api.websocket_connect(f"/ws/appel?client_id={client_id}") as ws:
        assert json.loads(ws.receive_text())["type"] == "erreur"
    assert api.get("/api/demo/clients").json() == []

    api.patch(f"/api/admin/clients/{client_id}", headers=entete(admin),
              json={"demo_publique": True, "premiere_phrase": "Bonjour, ici la démo web."})
    assert [c["nom"] for c in api.get("/api/demo/clients").json()] == ["Démo Web"]

    evenements, octets_recus = [], 0
    with api.websocket_connect(f"/ws/appel?client_id={client_id}&nom=Sara") as ws:
        def suivant():
            nonlocal octets_recus
            while True:
                msg = ws.receive()
                if msg.get("bytes"):
                    octets_recus += len(msg["bytes"])
                    continue
                if msg.get("text"):
                    e = json.loads(msg["text"])
                    evenements.append(e)
                    return e
                raise AssertionError(f"message inattendu {msg}")

        while not (e := suivant())["type"] == "texte":   # première phrase de l'IA
            pass
        assert e == {"type": "texte", "role": "ia", "texte": "Bonjour, ici la démo web."}
        while suivant()["type"] != "ecoute":              # l'IA a fini de parler
            pass
        parole = _parole_16k(0.6, 0.3) + _parole_16k(1.0, 0)
        for i in range(0, len(parole), 640):               # morceaux de 20 ms
            ws.send_bytes(parole[i:i + 640])
        while (e := suivant())["type"] != "fin":
            pass

    textes = [(e["role"], e["texte"]) for e in evenements if e["type"] == "texte"]
    assert textes[1] == ("appelant", "Bonjour, je voudrais un rendez-vous lundi.")
    assert textes[2][0] == "ia"
    resume = next(e for e in evenements if e["type"] == "resume")
    assert resume["texte"] == "Un client veut un rendez-vous lundi."
    assert octets_recus == 3 * int(16000 * 0.2) * 2           # 3 phrases de 0,2 s en 16 kHz

    with SessionLocale() as db:
        a = db.query(Appel).filter_by(client_id=client_id).one()
        assert (a.statut, a.direction, a.numero_appelant) == ("termine", "entrant", "Navigateur (Sara)")


# ------------------------------------------------------------ secours et démo
def test_cerveau_de_secours():
    from app.voix.secours import LLMAvecSecours

    class EnPanne:
        async def flux(self, messages):
            raise RuntimeError("limite atteinte")
            yield ""

        async def completer(self, messages):
            raise RuntimeError("limite atteinte")

    async def essai():
        llm = LLMAvecSecours(EnPanne(), FauxLLM())
        return "".join([m async for m in llm.flux([])]), await llm.completer([{"role": "system", "content": "x"}])

    texte, complet = asyncio.run(essai())
    assert texte == FauxLLM.reponse and complet == FauxLLM.reponse


def test_donnees_de_demo(api):
    from app.demo import creer_donnees_demo
    assert len(creer_donnees_demo()) == 3
    assert creer_donnees_demo() == []                    # rien en double
    assert len(creer_donnees_demo(reinitialiser=True)) == 3
    noms = [c["nom"] for c in api.get("/api/demo/clients").json()]
    assert {"Cabinet Dentaire Atlas", "Agence Immobilière Riad", "Restaurant Le Jardin"} <= set(noms)
    token = connecter(api, "agence@demo.ma", "demo1234")
    assert len(api.get("/api/moi/contacts", headers=entete(token)).json()) == 6
    appels = api.get("/api/moi/appels", headers=entete(token)).json()
    assert len(appels) > 2 and all(a["resultat"] for a in appels)      # historique fictif pour les statistiques


# ------------------------------------------------------------ agenda et rendez-vous
def _prochain_jour_ouvre(jours=2):
    from datetime import datetime, timedelta
    from app.agenda.creneaux import fuseau
    d = datetime.now(fuseau()) + timedelta(days=jours)
    while d.isoweekday() > 5:
        d += timedelta(days=1)
    return d.date().isoformat()


class LLMAgenda:
    """Faux cerveau qui réserve un rendez-vous et garde les scénarios reçus."""
    scenarios = []

    def __init__(self, jour):
        self.reponse = (f"Parfait Sara, c'est réservé à dix heures. [RDV: {jour} 10:00 | Sara Test | "
                        f"06 12 34 56 78 | contrôle] Au revoir ! [FIN]")

    async def flux(self, messages):
        self.scenarios.append(messages)
        for i in range(0, len(self.reponse), 7):
            yield self.reponse[i:i + 7]

    async def completer(self, messages):
        if "Résume" in messages[0]["content"]:
            return "Rendez-vous réservé."
        self.scenarios.append(messages)
        return self.reponse


def _appel_web(api, client_id):
    import json
    evenements = []
    with api.websocket_connect(f"/ws/appel?client_id={client_id}&nom=Sara") as ws:
        def suivant():
            while True:
                msg = ws.receive()
                if msg.get("text"):
                    e = json.loads(msg["text"])
                    evenements.append(e)
                    return e
        while suivant()["type"] != "ecoute":
            pass
        parole = _parole_16k(0.6, 0.3) + _parole_16k(1.0, 0)
        for i in range(0, len(parole), 640):
            ws.send_bytes(parole[i:i + 640])
        while suivant()["type"] != "fin":
            pass
    return evenements
