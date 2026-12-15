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


@pytest.fixture(autouse=True)
def _limites_remises_a_zero():
    """Chaque test repart avec des compteurs vides (limites de connexion et d'appels de démo)."""
    from app.routes import auth, client, web
    auth._echecs.vider()
    web._appels_par_heure.vider()
    for limite in (client.LIMITE_TESTS, client.LIMITE_VOIX, client.LIMITE_IMPORTS):
        limite.limiteur.vider()
    yield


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
        "nom": "Cabinet Dentaire Atlas", "email": "Atlas@test.ma", "mot_de_passe": "secret1-ok",
        "numero_telephone": "+212 522-000-000"})
    assert r.status_code == 201, r.text
    assert r.json()["numero_telephone"] == "212522000000"

    doublon = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "X", "email": "atlas@test.ma", "mot_de_passe": "secret1-ok"})
    assert doublon.status_code == 409

    api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Restaurant Riad", "email": "riad@test.ma", "mot_de_passe": "secret2-ok",
        "numero_telephone": "212522111111"})
    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Agence Immo", "email": "immo@test.ma", "mot_de_passe": "secret3-ok",
        "numero_telephone": "212522222222", "mode": "appels"})
    assert r.json()["mode"] == "appels"
    assert len(api.get("/api/admin/clients", headers=entete(admin)).json()) == 3
    assert "Page de démo" in api.get("/").text              # accueil
    assert "formConnexion" in api.get("/espace").text       # tableau de bord


def test_espace_client(api):
    token = connecter(api, "atlas@test.ma", "secret1-ok")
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

    token = connecter(api, "atlas@test.ma", "secret1-ok")
    appels = api.get("/api/moi/appels", headers=entete(token)).json()
    detail = api.get(f"/api/moi/appels/{appels[0]['id']}", headers=entete(token)).json()
    assert [m["role"] for m in detail["messages"]] == ["ia", "appelant", "ia"]
    assert detail["messages"][0]["texte"] == "Cabinet Atlas, bonjour !"
    assert detail["messages"][2]["texte"] == "Très bien, c'est noté pour lundi. Merci et au revoir !"

    stats = api.get("/api/moi/statistiques", headers=entete(token)).json()
    assert stats["nombre_appels"] == 1 and stats["appels_aujourdhui"] == 1

    # un autre client ne voit pas cet appel
    autre = connecter(api, "riad@test.ma", "secret2-ok")
    assert api.get(f"/api/moi/appels/{appels[0]['id']}", headers=entete(autre)).status_code == 404
    assert api.get("/api/moi/appels", headers=entete(autre)).json() == []


def test_client_suspendu(api):
    admin = connecter(api, "admin@test.ma", "admin-test")
    clients = api.get("/api/admin/clients", headers=entete(admin)).json()
    riad = next(c for c in clients if c["email"] == "riad@test.ma")
    api.patch(f"/api/admin/clients/{riad['id']}", headers=entete(admin), json={"actif": False})
    assert api.get("/interne/preparer-appel", params={"numero": "212522111111", "cle": "cle-test"}).text == "INCONNU"
    assert api.post("/api/auth/connexion", json={"email": "riad@test.ma", "mot_de_passe": "secret2-ok"}).status_code == 403


# ------------------------------------------------------------ modes et appels sortants
def test_modes(api):
    atlas = connecter(api, "atlas@test.ma", "secret1-ok")      # mode réception
    assert api.get("/api/moi/contacts", headers=entete(atlas)).status_code == 403
    assert api.put("/api/moi/campagne", headers=entete(atlas), json={"active": True}).status_code == 403
    # un client en mode « appels » ne reçoit pas d'appels
    assert api.get("/interne/preparer-appel", params={"numero": "212522222222", "cle": "cle-test"}).text == "INCONNU"


def test_appels_sortants(api):
    from app.config import reglages
    from app.models import Contact
    from app.telephonie import sortants

    immo = connecter(api, "immo@test.ma", "secret3-ok")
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
        "nom": "Bavarde", "email": "bavarde@test.ma", "mot_de_passe": "secret4-ok", "numero_telephone": "212522333333"})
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
        "nom": "Démo Web", "email": "web@test.ma", "mot_de_passe": "secret5-ok"})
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
    assert len(creer_donnees_demo()) == 4
    assert creer_donnees_demo() == []                    # rien en double
    assert len(creer_donnees_demo(reinitialiser=True)) == 4
    noms = [c["nom"] for c in api.get("/api/demo/clients").json()]
    assert {"Cabinet Dentaire Atlas", "Agence Immobilière Riad", "Restaurant Le Jardin", "Zinat Store"} <= set(noms)
    secteurs = {c["nom"]: c["secteur"] for c in api.get("/api/demo/clients").json()}
    assert secteurs["Cabinet Dentaire Atlas"] == "sante" and secteurs["Zinat Store"] == "ecommerce"
    boutique = entete(connecter(api, "boutique@demo.ma", "demo1234"))
    s = api.get("/api/moi/statistiques/detail?jours=30", headers=boutique).json()
    assert s["issues"]["confirmee"] > s["issues"]["annulee"] > 0 and s["langues"]["ar"] > 0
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


def test_prise_de_rendez_vous(api):
    from app.models import Contact, RendezVous
    from app.telephonie import sortants

    admin = connecter(api, "admin@test.ma", "admin-test")
    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Cabinet Agenda", "email": "agenda@test.ma", "mot_de_passe": "secret6-ok", "mode": "les_deux"})
    client_id = r.json()["id"]
    api.patch(f"/api/admin/clients/{client_id}", headers=entete(admin), json={"demo_publique": True})
    token = connecter(api, "agenda@test.ma", "secret6-ok")

    assert api.put("/api/moi/agenda", headers=entete(token), json={"plages_horaires": "n'importe quoi"}).status_code == 400
    a = api.put("/api/moi/agenda", headers=entete(token), json={
        "agenda_actif": True, "jours_ouverts": "1,2,3,4,5", "plages_horaires": "09:00-12:00", "rdv_duree": 30}).json()
    assert a["agenda_actif"] and len(a["prochains_creneaux"]) == 5 and a["google_configure"] is False

    jour = _prochain_jour_ouvre()
    ancien = fabrique._cache["llm"]
    fabrique.definir(llm_=LLMAgenda(jour))
    try:
        # le testeur au clavier montre le rendez-vous sans le réserver
        t = api.post("/api/moi/tester", headers=entete(token), json={"message": "Je voudrais un rendez-vous"}).json()
        assert t["reponse"] == "Parfait Sara, c'est réservé à dix heures. Au revoir !" and t["fin"]
        assert t["action"].startswith("📅 En vrai appel")
        assert api.get("/api/moi/rendez-vous", headers=entete(token)).json() == []

        # 1er appel : réservation réussie
        ev = _appel_web(api, client_id)
        assert "Créneaux LIBRES" in LLMAgenda.scenarios[-1][0]["content"]
        assert any("[RDV" in t.get("texte", "") for t in ev) is False          # le code n'est jamais montré/lu
        rdv_ev = [e for e in ev if e["type"] == "rdv"]
        assert rdv_ev[0]["ok"] and "10h" in rdv_ev[0]["message"]

        # 2e appel : même créneau -> refusé, l'IA est prévenue et rebondit
        ev2 = _appel_web(api, client_id)
        assert [e["ok"] for e in ev2 if e["type"] == "rdv"] == [False, False]
        assert "La réservation a échoué" in str(LLMAgenda.scenarios[-1])
    finally:
        fabrique.definir(llm_=ancien)

    liste = api.get("/api/moi/rendez-vous", headers=entete(token)).json()
    assert [(x["nom"], x["telephone"], x["motif"], x["statut"], x["source"], x["rappel_statut"]) for x in liste] == \
        [("Sara Test", "0612345678", "contrôle", "confirme", "navigateur", "prevu")]
    assert liste[0]["rappel_prevu_le"] is not None

    # rappel la veille programmé, lancé même si les appels automatiques sont en pause
    with SessionLocale() as db:
        rappel = db.query(Contact).filter_by(client_id=client_id).one()
        assert rappel.planifie_le is not None and "dix" not in rappel.details and "10h" in rappel.details
        from datetime import datetime, timedelta, timezone
        rappel.planifie_le = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
        rappel_id = rappel.id
    ancien_debut, ancienne_fin = None, None
    with SessionLocale() as db:
        c = db.get(Client, client_id)
        ancien_debut, ancienne_fin = c.heure_debut, c.heure_fin
        c.heure_debut, c.heure_fin = 0, 24
        db.commit()
    assert asyncio.run(sortants.tour()) == 1
    suivant = api.get("/interne/appels-sortants", params={"cle": "cle-test"}).json()
    assert suivant["numero"] == "0612345678"
    with SessionLocale() as db:
        assert db.get(Contact, rappel_id).statut == "en_cours"
        assert db.get(RendezVous, liste[0]["id"]).rappel_statut == "en_cours"

    # le client décroche le rappel et confirme
    class LLMConfirme(FauxLLM):
        reponse = "Parfait, je note que vous confirmez. À demain ! [CONFIRME_RDV] [FIN]"
    fabrique.definir(llm_=LLMConfirme())
    try:
        trames, raccroche = asyncio.run(faux_asterisk(suivant["uuid"]))
    finally:
        fabrique.definir(llm_=ancien)
    assert raccroche
    import time
    for _ in range(50):
        with SessionLocale() as db:
            if db.get(RendezVous, liste[0]["id"]).rappel_statut == "confirme":
                break
        time.sleep(0.05)
    r = api.get("/api/moi/rendez-vous", headers=entete(token)).json()[0]
    assert r["rappel_statut"] == "confirme"

    # annulation depuis le tableau de bord : annulé par le cabinet
    r = api.post(f"/api/moi/rendez-vous/{liste[0]['id']}/annuler", headers=entete(token))
    assert (r.json()["statut"], r.json()["annule_par"]) == ("annule", "cabinet")
    with SessionLocale() as db:
        assert db.query(RendezVous).filter_by(client_id=client_id, statut="confirme").count() == 0


def test_google_agenda(tmp_path, monkeypatch):
    """Google Agenda simulé : les événements existants bloquent des créneaux, et le RDV y est ajouté."""
    import json
    from datetime import datetime
    from app.agenda import google, service
    from app.agenda.creneaux import fuseau
    from app.config import reglages
    from app.models import Client as C

    cle = tmp_path / "google.json"
    cle.write_text(json.dumps({"client_email": "ia@projet.iam.gserviceaccount.com"}))
    monkeypatch.setattr(reglages, "google_compte_service", str(cle))
    jour = _prochain_jour_ouvre(3)
    occupe_debut = datetime.fromisoformat(f"{jour}T09:00").replace(tzinfo=fuseau())
    cree = {}

    class FauxGoogle:
        def freebusy(self):
            return self
        def query(self, body):
            self.q = body
            return self
        def events(self):
            return self
        def insert(self, calendarId, body):
            cree.update(body, agenda=calendarId)
            return self
        def execute(self):
            if cree and "id" not in cree:
                cree["id"] = "evt123"
                return {"id": "evt123"}
            return {"calendars": {"cabinet@gmail.com": {"busy": [
                {"start": occupe_debut.isoformat(), "end": occupe_debut.replace(hour=10).isoformat()}]}}}

    monkeypatch.setattr(google, "_service", lambda: FauxGoogle())
    assert google.configure() and google.email_compte_service() == "ia@projet.iam.gserviceaccount.com"

    with SessionLocale() as db:
        c = C(nom="G", email="g@test.ma", mot_de_passe_hash="x", mode="reception", agenda_actif=True,
              jours_ouverts="1,2,3,4,5", plages_horaires="09:00-12:00", rdv_duree=30,
              google_agenda_id="cabinet@gmail.com")
        db.add(c)
        db.commit()
        cid = c.id
    libres = [d for d in service.creneaux(cid) if d.date().isoformat() == jour]
    assert [d.strftime("%H:%M") for d in libres] == ["10:00", "10:30", "11:00", "11:30"]   # 9h-10h occupé
    res = service.reserver(cid, libres[0], "Karim", "0661234567", "contrôle")
    assert res.ok and cree["agenda"] == "cabinet@gmail.com" and cree["summary"] == "RDV Karim — contrôle"
    assert {"method": "popup", "minutes": 60} in cree["reminders"]["overrides"]


def test_rappel_pas_de_reponse_et_deplacement():
    """Le client ne répond pas au rappel ; puis, rappelé, il déplace son rendez-vous."""
    from datetime import datetime, timedelta, timezone
    from app.agenda import service
    from app.agenda.creneaux import fuseau
    from app.config import reglages
    from app.models import Contact, RendezVous
    from app.telephonie import sortants
    from app.telephonie.session_appel import SessionAppel

    with SessionLocale() as db:
        c = Client(nom="Rappels", email="rappels@test.ma", mot_de_passe_hash="x", mode="les_deux", agenda_actif=True,
                   jours_ouverts="1,2,3,4,5", plages_horaires="09:00-12:00", rdv_duree=30, heure_debut=0, heure_fin=24)
        db.add(c)
        db.commit()
        cid = c.id
    jour = _prochain_jour_ouvre(3)
    debut = datetime.fromisoformat(f"{jour}T09:00").replace(tzinfo=fuseau())
    res = service.reserver(cid, debut, "Omar", "0667778899", "contrôle", source="appel_recu")
    assert res.ok
    with SessionLocale() as db:
        rappel = db.query(Contact).filter_by(client_id=cid).one()
        rappel.planifie_le = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    # pas de réponse
    assert asyncio.run(sortants.tour()) == 1
    ancien = reglages.delai_sonnerie
    reglages.delai_sonnerie = -10
    try:
        asyncio.run(sortants.tour())
    finally:
        reglages.delai_sonnerie = ancien
    with SessionLocale() as db:
        assert db.get(RendezVous, res.rdv_id).rappel_statut == "sans_reponse"
        rappel_id = db.query(Contact).filter_by(client_id=cid).one().id

    # rappelé plus tard : il déplace son rendez-vous (nouveau RDV + annulation de l'ancien)
    class ConnMuette:
        taux = 8000
    session = SessionAppel(ConnMuette(), 0, "scénario", "Bonjour", contact_id=rappel_id, agenda_client_id=cid,
                           rdv_lie_id=res.rdv_id, source="rappel")
    nouveau = f"RDV: {jour} 10:30 | Omar | 0667778899 | contrôle"

    async def actions():
        session.preparer_agenda = lambda: asyncio.sleep(0)
        return await session._executer_actions(["ANNULER_RDV", nouveau])
    assert asyncio.run(actions()) is False
    with SessionLocale() as db:
        ancien_rdv = db.get(RendezVous, res.rdv_id)
        assert (ancien_rdv.statut, ancien_rdv.annule_par, ancien_rdv.rappel_statut) == ("annule", "client", "deplace")
        nouveau_rdv = db.query(RendezVous).filter_by(client_id=cid, statut="confirme").one()
        assert nouveau_rdv.source == "rappel" and nouveau_rdv.debut.hour in (10, 9)   # 10h30 locale


# ------------------------------------------------------------ base de connaissances
def _pdf_minimal(texte: str) -> bytes:
    """Petit PDF valide contenant une ligne de texte (pour tester l'import)."""
    contenu = f"BT /F1 12 Tf 72 720 Td ({texte}) Tj ET".encode("latin-1")
    objets = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
              b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
              b"/Resources << /Font << /F1 5 0 R >> >> >>",
              b"<< /Length " + str(len(contenu)).encode() + b" >>\nstream\n" + contenu + b"\nendstream",
              b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    sortie, positions = b"%PDF-1.4\n", []
    for i, o in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
    sortie += b"".join(f"{p:010d} 00000 n \n".encode() for p in positions)
    sortie += f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return sortie


class LLMQuiNeSaitPas(FauxLLM):
    recus = []
    reponse = ("Je ne sais pas, je transmets votre question à l'équipe. [QUESTION: Faites-vous des facettes dentaires ?] "
               "Au revoir ! [FIN]")

    async def flux(self, messages):
        self.recus.append(messages)
        async for m in super().flux(messages):
            yield m

    async def completer(self, messages):
        if "Résume" in messages[0]["content"]:
            return "Question sur les facettes transmise."
        self.recus.append(messages)
        return self.reponse


def test_base_de_connaissances(api):
    admin = connecter(api, "admin@test.ma", "admin-test")
    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Cabinet Savoir", "email": "savoir@test.ma", "mot_de_passe": "secret7-ok"})
    client_id = r.json()["id"]
    api.patch(f"/api/admin/clients/{client_id}", headers=entete(admin), json={"demo_publique": True})
    token = connecter(api, "savoir@test.ma", "secret7-ok")

    f = api.post("/api/moi/connaissances", headers=entete(token), json={
        "titre": "Parking", "contenu": "Un parking payant se trouve à 50 mètres, rue Ibnou Mounir."}).json()
    trouve = api.post("/api/moi/connaissances/chercher", headers=entete(token),
                      json={"question": "Où est-ce que je peux me garer ?"}).json()
    assert trouve and trouve[0]["titre"] == "Parking"
    assert api.post("/api/moi/connaissances/chercher", headers=entete(token),
                    json={"question": "Vous vendez des ordinateurs ?"}).json() == []
    api.put(f"/api/moi/connaissances/{f['id']}", headers=entete(token),
            json={"titre": "Parking", "contenu": "Parking gratuit pour les patients, au sous-sol."})
    trouve = api.post("/api/moi/connaissances/chercher", headers=entete(token), json={"question": "stationnement"}).json()
    assert "sous-sol" in trouve[0]["passage"]

    # import de documents
    r = api.post("/api/moi/connaissances/importer", headers=entete(token),
                 files={"fichier": ("tarifs.txt", "Detartrage : 400 dirhams.\n\nBlanchiment : 2500 dirhams.".encode(), "text/plain")})
    assert r.status_code == 201 and r.json()["titre"] == "tarifs"
    r = api.post("/api/moi/connaissances/importer", headers=entete(token),
                 files={"fichier": ("horaires.pdf", _pdf_minimal("Ouvert le samedi de 9h a 13h"), "application/pdf")})
    assert r.status_code == 201 and "samedi" in r.json()["contenu"]
    assert api.post("/api/moi/connaissances/importer", headers=entete(token),
                    files={"fichier": ("photo.jpg", b"xx", "image/jpeg")}).status_code == 400
    trouve = api.post("/api/moi/connaissances/chercher", headers=entete(token),
                      json={"question": "c'est combien le détartrage ?"}).json()
    assert trouve[0]["titre"] == "tarifs"

    ancien = fabrique._cache["llm"]
    fabrique.definir(llm_=LLMQuiNeSaitPas())
    try:
        # le testeur au clavier : l'IA reçoit les extraits utiles, et signale ce qu'elle ne sait pas
        t = api.post("/api/moi/tester", headers=entete(token), json={"message": "Je peux me garer chez vous ?"}).json()
        assert "BASE DE CONNAISSANCES" in LLMQuiNeSaitPas.recus[-1][0]["content"]
        assert "sous-sol" in LLMQuiNeSaitPas.recus[-1][0]["content"]
        assert t["action"].startswith("❓") and api.get("/api/moi/questions", headers=entete(token)).json() == []

        # un vrai appel : la question est enregistrée pour l'équipe
        ev = _appel_web(api, client_id)
        assert any(e["type"] == "note" for e in ev)
    finally:
        fabrique.definir(llm_=ancien)

    questions = api.get("/api/moi/questions", headers=entete(token)).json()
    assert [q["question"] for q in questions] == ["Faites-vous des facettes dentaires ?"]

    # l'entreprise répond : la réponse devient une fiche, l'IA la trouvera la prochaine fois
    r = api.post(f"/api/moi/questions/{questions[0]['id']}/repondre", headers=entete(token),
                 json={"reponse": "Oui, les facettes en céramique coûtent 3000 dirhams par dent."})
    assert r.status_code == 201 and r.json()["source"] == "question"
    assert api.get("/api/moi/questions", headers=entete(token)).json() == []
    trouve = api.post("/api/moi/connaissances/chercher", headers=entete(token),
                      json={"question": "quel est le prix des facettes ?"}).json()
    assert "3000" in trouve[0]["passage"]

    # isolation : un autre client ne voit pas ces fiches
    autre = connecter(api, "atlas@test.ma", "secret1-ok")
    assert api.get("/api/moi/connaissances", headers=entete(autre)).json() == []


# ------------------------------------------------------------ silence, incompréhension, transfert
def _client_web(api, email, **champs):
    admin = connecter(api, "admin@test.ma", "admin-test")
    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": email.split("@")[0].title(), "email": email, "mot_de_passe": "secret9-ok"})
    cid = r.json()["id"]
    api.patch(f"/api/admin/clients/{cid}", headers=entete(admin), json={"demo_publique": True, **champs})
    return cid


def _evenements_jusqua_fin(ws, envoyer=None):
    import json
    evenements, envoye = [], False
    while True:
        msg = ws.receive()
        if not msg.get("text"):
            continue
        e = json.loads(msg["text"])
        evenements.append(e)
        if e["type"] == "ecoute" and envoyer and not envoye:
            envoye = True
            for i in range(0, len(envoyer), 640):
                ws.send_bytes(envoyer[i:i + 640])
        if e["type"] == "fin":
            return evenements


def test_silence_relance_puis_raccroche(api, monkeypatch):
    from app.config import reglages
    from app.telephonie.session_appel import PHRASE_RELANCE, PHRASE_SILENCE_FIN
    monkeypatch.setattr(reglages, "silence_relance", 0.6)
    cid = _client_web(api, "silence@test.ma")
    with api.websocket_connect(f"/ws/appel?client_id={cid}") as ws:
        ev = _evenements_jusqua_fin(ws)            # on ne dit rien du tout
    textes = [e["texte"] for e in ev if e["type"] == "texte"]
    assert textes[1:] == [PHRASE_RELANCE, PHRASE_SILENCE_FIN]


def test_audio_incompris_puis_transfert(api, monkeypatch):
    from app.telephonie.session_appel import PHRASES_PAS_ENTENDU

    class STTCapricieux:
        n = 0

        def transcrire(self, audio, contexte=""):
            STTCapricieux.n += 1
            return "" if STTCapricieux.n == 1 else "Je veux parler à quelqu'un, c'est urgent."

    class LLMTransfert(FauxLLM):
        reponse = "Bien sûr, je vous passe tout de suite un membre de l'équipe. [TRANSFERT]"

    cid = _client_web(api, "transfert@test.ma", numero_transfert="0522112233")
    anciens = (fabrique._cache["stt"], fabrique._cache["llm"])
    fabrique.definir(stt_=STTCapricieux(), llm_=LLMTransfert())
    try:
        parole = _parole_16k(1.2, 0.3) + _parole_16k(1.0, 0)
        with api.websocket_connect(f"/ws/appel?client_id={cid}") as ws:
            import json
            ev, envois = [], 0
            while True:
                msg = ws.receive()
                if not msg.get("text"):
                    continue
                e = json.loads(msg["text"])
                ev.append(e)
                if e["type"] == "ecoute" and envois < 2:      # parle, puis reparle après « vous pouvez répéter ? »
                    envois += 1
                    for i in range(0, len(parole), 640):
                        ws.send_bytes(parole[i:i + 640])
                if e["type"] == "fin":
                    break
    finally:
        fabrique.definir(stt_=anciens[0], llm_=anciens[1])

    textes = [e["texte"] for e in ev if e["type"] == "texte"]
    assert PHRASES_PAS_ENTENDU[0] in textes                     # 1er essai incompris : elle fait répéter
    assert "Je veux parler à quelqu'un, c'est urgent." in textes
    assert any(e["type"] == "note" and e["texte"].startswith("Transfert") for e in ev)
    with SessionLocale() as db:
        appel = db.query(Appel).filter_by(client_id=cid).one()
        assert appel.transfert_vers == "0522112233"
        uuid_appel = appel.uuid
    assert api.get("/interne/transfert", params={"uuid": uuid_appel, "cle": "cle-test"}).text == "0522112233"


# ------------------------------------------------------------ paramètres, notifications, sécurité
def test_parametres_notifications_et_securite(api, monkeypatch):
    import time
    from app import notifications
    from app.config import reglages

    cid = _client_web(api, "notif@test.ma")
    token = connecter(api, "notif@test.ma", "secret9-ok")
    h = entete(token)

    p = api.get("/api/moi/parametres", headers=h).json()
    assert p["email_disponible"] is False and p["telegram_disponible"] is False
    assert api.put("/api/moi/parametres", headers=h, json={"notif_email": "pas-un-email"}).status_code == 400
    p = api.put("/api/moi/parametres", headers=h, json={"notif_email": "accueil@cabinet.ma",
                                                        "numero_transfert": "+212 6 61 23 45 67"}).json()
    assert p["notif_email"] == "accueil@cabinet.ma" and p["numero_transfert"] == "212661234567"
    assert api.post("/api/moi/parametres/notifications/tester", headers=h).status_code == 400   # rien de configuré

    # la plateforme configure l'e-mail et Telegram (simulés)
    envoyes = []
    monkeypatch.setattr(reglages, "smtp_hote", "smtp.test")
    monkeypatch.setattr(reglages, "smtp_utilisateur", "robot@test")
    monkeypatch.setattr(reglages, "smtp_mot_de_passe", "x")
    monkeypatch.setattr(reglages, "telegram_bot_token", "123:abc")
    monkeypatch.setattr(notifications, "envoyer_email", lambda dest, sujet, texte: envoyes.append(("email", dest, texte)))
    monkeypatch.setattr(notifications, "envoyer_telegram", lambda chat, texte: envoyes.append(("telegram", chat, texte)))
    code = notifications.code_liaison(cid)
    monkeypatch.setattr(notifications, "_telegram", lambda methode, **k: {
        "getMe": {"result": {"username": "AssistanteDemoBot"}},
        "getUpdates": {"result": [{"message": {"text": f"/start {code}", "chat": {"id": 987654}}}]}}[methode])
    notifications.nom_du_bot.cache_clear()

    p = api.get("/api/moi/parametres", headers=h).json()
    assert p["bot_telegram"] == "AssistanteDemoBot" and p["code_telegram"] == code and not p["telegram_lie"]
    assert api.post("/api/moi/parametres/telegram/lier", headers=h).json()["telegram_lie"] is True
    r = api.post("/api/moi/parametres/notifications/tester", headers=h)
    assert r.status_code == 200 and {e[0] for e in envoyes} == {"email", "telegram"}

    # après un appel, le résumé part tout seul
    envoyes.clear()
    _appel_web(api, cid)
    for _ in range(50):
        if len(envoyes) >= 2:
            break
        time.sleep(0.05)
    assert {e[0] for e in envoyes} == {"email", "telegram"}
    assert "Un client veut un rendez-vous lundi." in envoyes[0][2]
    assert envoyes[1][1] == "987654"
    notifications.nom_du_bot.cache_clear()

    # mot de passe
    assert api.post("/api/moi/parametres/mot-de-passe", headers=h,
                    json={"ancien": "faux", "nouveau": "nouveau-mdp-1"}).status_code == 400
    assert api.post("/api/moi/parametres/mot-de-passe", headers=h,
                    json={"ancien": "secret9-ok", "nouveau": "nouveau-mdp-1"}).status_code == 204
    connecter(api, "notif@test.ma", "nouveau-mdp-1")

    # trop d'essais de connexion ratés : blocage temporaire
    for _ in range(5):
        assert api.post("/api/auth/connexion", json={"email": "notif@test.ma", "mot_de_passe": "x"}).status_code == 401
    assert api.post("/api/auth/connexion", json={"email": "notif@test.ma", "mot_de_passe": "nouveau-mdp-1"}).status_code == 429


# ------------------------------------------------------------ statistiques
def test_analyse_et_statistiques(api):
    import asyncio
    from app.conversation import analyser_appel

    class LLMJson:
        async def completer(self, messages):
            return 'Voici :\n{"resume": "Question sur les tarifs.", "motif": "Tarifs", "sentiment": "négatif", "resultat": "information"}'
    a = asyncio.run(analyser_appel(LLMJson(), [("appelant", "c'est combien ?")]))
    assert a == {"resume": "Question sur les tarifs.", "motif": "tarifs", "sentiment": "negatif", "resultat": "information"}

    from app.demo import creer_donnees_demo
    creer_donnees_demo()
    h = entete(connecter(api, "cabinet@demo.ma", "demo1234"))
    s = api.get("/api/moi/statistiques/detail?jours=30", headers=h).json()
    k = s["indicateurs"]
    assert k["appels"] > 50 and k["recus"] + k["emis"] == k["appels"]
    assert len(s["par_jour"]) == 30 and len(s["par_heure"]) == 24
    assert sum(j["recus"] + j["emis"] for j in s["par_jour"]) == k["appels"]
    assert sum(s["sentiments"].values()) > 0 and s["motifs"][0]["nombre"] >= s["motifs"][-1]["nombre"]
    assert 0 <= k["taux_rdv"] <= 100 and k["questions_ouvertes"] == 2
    assert api.get("/api/moi/statistiques/detail?jours=7", headers=h).json()["indicateurs"]["appels"] < k["appels"]

    r = api.get("/api/moi/export/appels.csv", headers=h)
    assert r.status_code == 200 and r.text.startswith("﻿date;sens;numero")
    assert len(r.text.strip().splitlines()) >= k["appels"]
    r = api.get("/api/moi/export/rendez-vous.csv", headers=h)
    assert "Salma Bennani" in r.text
    assert api.get("/api/moi/export/appels.csv").status_code == 401


# ------------------------------------------------------------ multilingue, site web, contacts
def test_multilingue_darija(api):
    import json

    class STTDarija:
        def transcrire(self, audio, contexte=""):
            raise AssertionError("en mode multilingue, la langue doit être détectée")

        def transcrire_langue(self, audio, contexte=""):
            return "السلام عليكم، بغيت ناخد موعد", "ar"

    class LLMDarija(FauxLLM):
        reponse = "واخا، كتبت ليك الموعد. بسلامة! [FIN]"

    cid = _client_web(api, "darija@test.ma", multilingue=True, voix="fr-FR-DeniseNeural")
    anciens = (fabrique._cache["stt"], fabrique._cache["llm"])
    FauxTTS.voix_utilisees.clear()
    fabrique.definir(stt_=STTDarija(), llm_=LLMDarija())
    try:
        with api.websocket_connect(f"/ws/appel?client_id={cid}") as ws:
            ev = _evenements_jusqua_fin(ws, envoyer=_parole_16k(1.0, 0.3) + _parole_16k(1.0, 0))
    finally:
        fabrique.definir(stt_=anciens[0], llm_=anciens[1])
    assert FauxTTS.voix_utilisees[0] == "fr-FR-DeniseNeural"          # accueil en français
    assert "ar-MA-MounaNeural" in FauxTTS.voix_utilisees              # réponse en darija, voix marocaine
    assert any(e["type"] == "note" and "darija" in e["texte"] for e in ev)
    with SessionLocale() as db:
        assert db.query(Appel).filter_by(client_id=cid).one().langue == "ar"

    from app.langues import langue_du_texte, voix_pour
    from app.conversation import en_phrases, prompt_systeme, Contexte
    assert langue_du_texte("واخا، غادي نشوف") == "ar" and langue_du_texte("Bonjour Karim") == "fr"
    assert voix_pour("ar", "fr-FR-HenriNeural") == "ar-MA-JamalNeural"
    assert voix_pour("en", "fr-FR-VivienneMultilingualNeural") == "fr-FR-VivienneMultilingualNeural"
    assert voix_pour("fr", "fr-FR-HenriNeural") == "fr-FR-HenriNeural"
    assert "darija" in prompt_systeme("x", Contexte(multilingue=True)) and "darija" not in prompt_systeme("x")

    async def morceaux():
        yield "واش مزيان؟ إيه."
    import asyncio

    async def lire():
        return [p async for p in en_phrases(morceaux())]
    assert asyncio.run(lire()) == ["واش مزيان؟", "إيه."]


def test_apprendre_du_site_web(api, monkeypatch):
    from app import site_web
    page, liens = site_web.lire_html(
        "<title>Tarifs</title><nav><a href='/contact'>Contact</a></nav><script>x()</script>"
        "<p>Détartrage : 400 DH</p><p>Détartrage : 400 DH</p><footer>©</footer>", "https://exemple.ma/tarifs")
    assert page.titre == "Tarifs" and page.texte == "Détartrage : 400 DH" and liens == ["https://exemple.ma/contact"]
    for interdite in ("http://127.0.0.1:8000", "localhost", "http://10.0.0.5/admin"):
        with pytest.raises(ValueError):
            site_web.verifier_url(interdite)

    appels = []

    def faux_explorer(url):
        appels.append(url)
        return [site_web.Page("https://garage.ma/", "Garage Atlas", "Réparation et entretien de toutes marques."),
                site_web.Page("https://garage.ma/tarifs", "Nos tarifs", "Vidange complète : 450 dirhams, pièces comprises.")]
    monkeypatch.setattr(site_web, "explorer", faux_explorer)
    h = entete(connecter(api, *_compte_client(api, "garage@test.ma")))
    r = api.post("/api/moi/connaissances/importer-site", headers=h, json={"url": "garage.ma"})
    assert r.status_code == 201 and [f["titre"] for f in r.json()] == ["Garage Atlas", "Nos tarifs"]
    api.post("/api/moi/connaissances/importer-site", headers=h, json={"url": "garage.ma"})   # relancé : pas de doublon
    fiches = api.get("/api/moi/connaissances", headers=h).json()
    assert len(fiches) == 2 and all(f["source"] == "site" for f in fiches)
    trouve = api.post("/api/moi/connaissances/chercher", headers=h, json={"question": "combien coûte une vidange ?"}).json()
    assert "450 dirhams" in trouve[0]["passage"]

    monkeypatch.setattr(site_web, "explorer", lambda url: [])
    assert api.post("/api/moi/connaissances/importer-site", headers=h, json={"url": "vide.ma"}).status_code == 400


def _compte_client(api, email, mode="les_deux"):
    admin = connecter(api, "admin@test.ma", "admin-test")
    api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": email.split("@")[0].title(), "email": email, "mot_de_passe": "secret9-ok", "mode": mode})
    return email, "secret9-ok"


def test_contacts_avec_informations_et_resultat(api):
    from app.conversation import lire_issue
    assert lire_issue("ISSUE: Confirmée") == ("confirmee", "")
    assert lire_issue("ISSUE: modifiée | livraison samedi") == ("modifiee", "livraison samedi")
    assert lire_issue("ISSUE: n'importe quoi") is None and lire_issue("FIN") is None

    h = entete(connecter(api, *_compte_client(api, "shop@test.ma")))
    r = api.post("/api/moi/contacts", headers=h, json=[
        {"nom": "Hiba", "numero": "0612345678", "details": "Commande 7 : caftan, 890 DH"}])
    assert r.status_code == 201 and r.json()[0]["details"] == "Commande 7 : caftan, 890 DH"
    assert r.json()[0]["issue"] is None

    # dans le testeur, le code de résultat est expliqué au client
    class LLMIssue(FauxLLM):
        reponse = "Parfait, votre commande est confirmée. Bonne journée ! [ISSUE: confirmee] [FIN]"
    ancien = fabrique._cache["llm"]
    fabrique.definir(llm_=LLMIssue())
    try:
        t = api.post("/api/moi/tester", headers=h, json={"type": "sortant", "message": "Oui je confirme", "historique": []}).json()
    finally:
        fabrique.definir(llm_=ancien)
    assert t["fin"] and "confirmee" in t["action"] and "[" not in t["reponse"]


def test_admin_ouvre_espace_client(api):
    email, mdp = _compte_client(api, "espace@test.ma")
    admin = entete(connecter(api, "admin@test.ma", "admin-test"))
    cid = next(c["id"] for c in api.get("/api/admin/clients", headers=admin).json() if c["email"] == email)
    r = api.post(f"/api/admin/clients/{cid}/ouvrir", headers=admin)
    assert r.status_code == 200 and r.json()["role"] == "client"
    assert api.get("/api/moi", headers=entete(r.json()["token"])).json()["email"] == email
    client = entete(connecter(api, email, mdp))
    assert api.post(f"/api/admin/clients/{cid}/ouvrir", headers=client).status_code == 403


# ------------------------------------------------------------ sécurité
def test_securite_secrets_par_defaut(api, monkeypatch):
    import jwt
    from app.config import reglages, CLES_EXEMPLE
    # la clé de signature n'est jamais une valeur d'exemple : un jeton forgé avec est refusé
    assert reglages.cle_secrete not in CLES_EXEMPLE and len(reglages.cle_secrete) >= 16
    for cle in ("change-moi-en-production", "remplace-par-une-longue-chaine-aleatoire"):
        faux = jwt.encode({"sub": "admin", "role": "admin", "exp": 4102444800}, cle, algorithm="HS256")
        assert api.get("/api/admin/clients", headers=entete(faux)).status_code == 401

    # administration fermée tant que le mot de passe est celui de l'exemple
    monkeypatch.setattr(reglages, "admin_mot_de_passe", "un-mot-de-passe-solide")
    r = api.post("/api/auth/connexion", json={"email": "admin@test.ma", "mot_de_passe": "un-mot-de-passe-solide"})
    assert r.status_code == 403 and "ADMIN_MOT_DE_PASSE" in r.json()["detail"]
    monkeypatch.setattr(reglages, "admin_mot_de_passe", "admin")
    assert api.post("/api/auth/connexion", json={"email": "admin@test.ma", "mot_de_passe": "admin"}).status_code == 403

    # routes d'Asterisk : avec la clé d'exemple, jamais à travers un tunnel
    monkeypatch.setattr(reglages, "cle_interne", "cle-asterisk-a-changer")
    url = "/interne/preparer-appel?numero=212500000000&cle=cle-asterisk-a-changer"
    assert api.get(url, headers={"cf-connecting-ip": "41.250.1.2"}).status_code == 403
    assert api.get(url).status_code == 200                     # depuis la machine elle-même


def test_securite_connexion_et_mots_de_passe(api):
    admin = entete(connecter(api, "admin@test.ma", "admin-test"))
    r = api.post("/api/admin/clients", headers=admin, json={"nom": "Court", "email": "court@test.ma", "mot_de_passe": "1234567"})
    assert r.status_code == 422                                # 8 caractères minimum
    _compte_client(api, "brute@test.ma")
    # 5 échecs depuis une adresse -> bloquée ; une autre adresse (derrière le tunnel) ne l'est pas
    for _ in range(5):
        api.post("/api/auth/connexion", headers={"cf-connecting-ip": "1.1.1.1"},
                 json={"email": "brute@test.ma", "mot_de_passe": "mauvais-mdp"})
    assert api.post("/api/auth/connexion", headers={"cf-connecting-ip": "1.1.1.1"},
                    json={"email": "brute@test.ma", "mot_de_passe": "secret9-ok"}).status_code == 429
    assert api.post("/api/auth/connexion", headers={"cf-connecting-ip": "2.2.2.2"},
                    json={"email": "brute@test.ma", "mot_de_passe": "secret9-ok"}).status_code == 200
    # un très long mot de passe ne fait pas planter la connexion
    assert api.post("/api/auth/connexion", json={"email": "brute@test.ma", "mot_de_passe": "é" * 150}).status_code == 401


def test_securite_isolation_entre_clients(api):
    """Un client ne peut ni lire ni modifier les données d'un autre, ni accéder à l'administration."""
    a = entete(connecter(api, *_compte_client(api, "isol-a@test.ma")))
    b = entete(connecter(api, *_compte_client(api, "isol-b@test.ma")))
    fiche = api.post("/api/moi/connaissances", headers=a, json={"titre": "Privé", "contenu": "Code du coffre : 1234"}).json()
    contact = api.post("/api/moi/contacts", headers=a, json=[{"nom": "Client de A", "numero": "0611111111"}]).json()[0]
    assert api.put(f"/api/moi/connaissances/{fiche['id']}", headers=b, json={"titre": "x", "contenu": "y"}).status_code == 404
    assert api.delete(f"/api/moi/connaissances/{fiche['id']}", headers=b).status_code == 404
    assert api.delete(f"/api/moi/contacts/{contact['id']}", headers=b).status_code == 404
    assert all(f["titre"] != "Privé" for f in api.get("/api/moi/connaissances", headers=b).json())
    assert api.get("/api/admin/clients", headers=b).status_code == 403
    assert api.get("/api/moi/connaissances").status_code == 401


def test_securite_en_tetes_et_exports(api):
    r = api.get("/")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "Administration" not in r.text                     # l'administration n'est pas annoncée au public
    from app.routes.statistiques import _cellule
    assert _cellule("=HYPERLINK(\"http://pirate\")") == "'=HYPERLINK(\"http://pirate\")"
    assert _cellule("+212600000000") == "'+212600000000" and _cellule("Bonjour") == "Bonjour" and _cellule(42) == 42


def test_securite_demo_limitee_par_visiteur(api):
    from app.routes import web
    cid = _client_web(api, "limite@test.ma")
    for _ in range(12):
        web._appels_par_heure.noter("testclient")
    with api.websocket_connect(f"/ws/appel?client_id={cid}") as ws:
        ev = ws.receive_json()
    assert ev["type"] == "erreur" and "une heure" in ev["message"]



def test_securite_attaques_supplementaires(api):
    """Tickets d'appel à usage unique, documentation cachée, envois énormes, limites par appel."""
    from app.protection import tickets_appel
    cid = _client_web(api, "ticket@test.ma")
    with SessionLocale() as db:
        c = db.get(Client, cid)
        c.demo_publique = False
        db.commit()
    with api.websocket_connect(f"/ws/appel?client_id={cid}&ticket=invente") as ws:
        assert ws.receive_json()["type"] == "erreur"                      # assistante privée, faux ticket
    ticket = tickets_appel.creer(cid)
    assert tickets_appel.utiliser(ticket) == cid and tickets_appel.utiliser(ticket) is None   # usage unique
    h = entete(connecter(api, "ticket@test.ma", "secret9-ok"))
    assert "ticket" in api.post("/api/moi/ticket-appel", headers=h).json()
    assert api.get("/docs").status_code == 404 and api.get("/openapi.json").status_code == 404
    gros = "x" * (13 * 1024 * 1024)
    assert api.post("/api/moi/connaissances", headers=h, json={"titre": "t", "contenu": gros}).status_code == 413
    from app.telephonie.session_appel import MAX_QUESTIONS_PAR_APPEL, MAX_RESERVATIONS_PAR_APPEL
    assert MAX_RESERVATIONS_PAR_APPEL <= 3 and MAX_QUESTIONS_PAR_APPEL <= 5
    from app.notifications import code_liaison
    assert len(code_liaison(1).split("-")[-1]) == 10


def test_cerveau_groq_modele_retire_et_reflexion_cachee():
    """Groq retire régulièrement des modèles : la plateforme passe toute seule au suivant,
    et la réflexion des modèles « qui réfléchissent » n'est jamais lue à voix haute."""
    import asyncio
    from types import SimpleNamespace as N
    from app.voix import en_ligne

    class Flux:
        def __init__(self, morceaux):
            self.morceaux = morceaux

        def __aiter__(self):
            async def g():
                for m in self.morceaux:
                    yield N(choices=[N(delta=N(content=m))])
            return g()

    class API:
        modeles = []

        async def create(self, model, messages, **options):
            self.modeles.append((model, options))
            if model == "llama-3.3-70b-versatile":
                raise Exception("Error code: 400 - The model has been decommissioned (model_decommissioned)")
            return Flux(["<thi", "nk>je réfléchis</thi", "nk>Bonjour ! Demain à ", "dix heures, ça vous va ?"])

    llm = en_ligne.GroqLLM.__new__(en_ligne.GroqLLM)
    en_ligne._LLMCompatibleOpenAI.__init__(llm, "http://x", "cle", "llama-3.3-70b-versatile")
    api = API()
    llm.client = N(chat=N(completions=api))

    async def lire():
        return "".join([m async for m in llm.flux([{"role": "user", "content": "J'ai mal à une dent"}])])
    assert asyncio.run(lire()) == "Bonjour ! Demain à dix heures, ça vous va ?"
    assert llm.modele == "openai/gpt-oss-120b"
    assert api.modeles[-1][1]["extra_body"] == {"reasoning_effort": "low", "include_reasoning": False}



def test_cerveau_groq_rotation_quand_quota_atteint():
    """Quota gratuit atteint (429) sur un modèle : le suivant répond tout de suite, sans attendre,
    et le premier est réessayé quand son quota revient."""
    import asyncio
    from types import SimpleNamespace as N
    from app.voix import en_ligne

    class Quota(Exception):
        status_code = 429
        response = N(headers={"retry-after": "12"})

    class API:
        def __init__(self):
            self.essais = []

        async def create(self, model, messages, **options):
            self.essais.append(model)
            if model == "openai/gpt-oss-120b":
                raise Quota("Rate limit reached for model openai/gpt-oss-120b")
            return N(choices=[N(message=N(content=f"réponse de {model}"))])

    llm = en_ligne.GroqLLM.__new__(en_ligne.GroqLLM)
    en_ligne._LLMCompatibleOpenAI.__init__(llm, "http://x", "cle", "openai/gpt-oss-120b")
    api = API()
    llm.client = N(chat=N(completions=api))
    assert asyncio.run(llm.completer([])) == "réponse de openai/gpt-oss-20b"
    assert api.essais == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    asyncio.run(llm.completer([]))                       # pendant le repos, on ne réessaie pas le modèle saturé
    assert api.essais[-1] == "openai/gpt-oss-20b" and api.essais.count("openai/gpt-oss-120b") == 1
    assert llm.client is not None and en_ligne._options_modele("qwen/qwen3.8-27b", 250)["extra_body"]["reasoning_effort"] == "none"



def test_entrepot_de_donnees_power_bi(api):
    """Export en schéma en étoile : faits + dimensions reliés par des clés, pour Power BI ou DuckDB."""
    import csv as csvmod
    import io
    import zipfile
    from app.demo import creer_donnees_demo
    creer_donnees_demo()
    h = entete(connecter(api, "boutique@demo.ma", "demo1234"))
    r = api.get("/api/moi/export/entrepot.zip", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert set(z.namelist()) == {"fait_appels.csv", "fait_rendez_vous.csv", "dim_date.csv", "dim_client.csv", "LISEZMOI.txt"}
    lire = lambda nom: list(csvmod.DictReader(io.StringIO(z.read(nom).decode("utf-8-sig"))))
    appels, dates, clients = lire("fait_appels.csv"), lire("dim_date.csv"), lire("dim_client.csv")
    assert len(appels) > 50 and len(clients) == 1 and clients[0]["secteur"] == "ecommerce"
    ids_dates = {d["date_id"] for d in dates}
    assert all(a["date_id"] in ids_dates for a in appels)                 # intégrité référentielle
    assert {a["client_id"] for a in appels} == {clients[0]["client_id"]}  # aucune donnée d'un autre client
    jours = sorted(int(d["date_id"]) for d in dates)
    assert len(jours) == len(set(jours))                                   # calendrier sans doublon
    admin = entete(connecter(api, "admin@test.ma", "admin-test"))
    tout = zipfile.ZipFile(io.BytesIO(api.get("/api/admin/export/entrepot.zip", headers=admin).content))
    assert len(list(csvmod.DictReader(io.StringIO(tout.read("dim_client.csv").decode("utf-8-sig"))))) >= 4
    assert api.get("/api/admin/export/entrepot.zip", headers=h).status_code == 403
