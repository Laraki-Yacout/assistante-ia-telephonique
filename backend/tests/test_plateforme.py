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


def test_prise_de_rendez_vous(api):
    from app.models import Contact, RendezVous
    from app.telephonie import sortants

    admin = connecter(api, "admin@test.ma", "admin-test")
    r = api.post("/api/admin/clients", headers=entete(admin), json={
        "nom": "Cabinet Agenda", "email": "agenda@test.ma", "mot_de_passe": "secret6", "mode": "les_deux"})
    client_id = r.json()["id"]
    api.patch(f"/api/admin/clients/{client_id}", headers=entete(admin), json={"demo_publique": True})
    token = connecter(api, "agenda@test.ma", "secret6")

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
