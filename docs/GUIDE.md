# Guide d'installation et d'utilisation

## Le plus simple (Windows)

| Fichier | Quand | Ce qu'il fait |
|---|---|---|
| `installer.bat` | la première fois, et après chaque nouvelle version | crée l'environnement Python, installe tout, crée `.env`, prépare les comptes de démo |
| `lancer.bat` | à chaque fois | démarre le site et ouvre le navigateur |
| `mettre_en_ligne.bat` | pour montrer la démo à quelqu'un | démarre le site et donne un lien public `https://….trycloudflare.com` |

Les comptes de démo ont tous le mot de passe `demo1234` :
- `cabinet@demo.ma` : cabinet dentaire, rendez-vous, darija ;
- `boutique@demo.ma` : e-commerce, confirmation des commandes ;
- `restaurant@demo.ma` : réservations ;
- `agence@demo.ma` : appels de prospects.

## Démarrer sur ton PC (sans Docker)

1. Installe Python 3.11 ou 3.12, puis Ollama, puis : `ollama pull qwen2.5:3b`
2. Copie `.env.example` en `.env` et change au minimum les mots de passe.
3. Dans un terminal :
   ```
   cd backend
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   python -m piper.download_voices fr_FR-siwis-medium --download-dir voices
   uvicorn app.main:app --port 8000
   ```
4. Ouvre http://localhost:8000/espace?admin (l'administration n'est pas affichée sur l'accueil public) et connecte-toi avec `ADMIN_EMAIL` / `ADMIN_MOT_DE_PASSE`.
5. Crée un client, choisis ce que fait l'IA, puis connecte-toi avec son compte :
   - **Scénario** : écrire le(s) scénario(s) ;
   - **Tester** : discuter avec l'IA au clavier ;
   - **Contacts à appeler** (modes « appels » et « les deux ») : coller la liste, régler les horaires, démarrer.

## Tester à la voix (sans téléphone)

```
cd outils
pip install sounddevice numpy
python simuler_appel.py 212522000000 --cle <CLE_INTERNE>     tu appelles le client -> l'IA répond
python simuler_appel.py --recevoir --cle <CLE_INTERNE>       l'IA t'appelle (contacts à appeler)
```
Le script fait exactement ce que fera Asterisk. Pour `--recevoir`, laisse `LANCEUR_SORTANT=simulateur` dans `.env`.
Les appels apparaissent ensuite dans le tableau de bord.

## Démarrer avec Docker (serveur / production)

```
cp .env.example .env        (puis modifie-le)
docker compose up -d --build
docker compose exec ollama ollama pull qwen2.5:3b
```

## Brancher un vrai téléphone (Asterisk)

Asterisk tourne sous Linux : sur Windows, utilise **WSL (Ubuntu)**, sur un serveur, directement.
1. `sudo apt install asterisk`, puis vérifie les modules : `asterisk -rx "module show like audiosocket"` et `asterisk -rx "module show like curl"`.
2. Copie `asterisk/extensions.conf`, `pjsip.conf` et `manager.conf` dans `/etc/asterisk/`.
   Mets la même `CLE_INTERNE` et le même `AMI_SECRET` que dans `.env`, et l'adresse de la plateforme
   si elle n'est pas sur la même machine.
3. `sudo systemctl restart asterisk`
4. Dans `.env` : `LANCEUR_SORTANT=ami` pour que les appels sortants passent par Asterisk.
5. Pour tester avec un softphone gratuit (MicroSIP, Zoiper) connecté au compte `testeur` :
   - appel reçu : compose le numéro d'un client ;
   - appel sortant : mets `CANAL_SORTANT=PJSIP/testeur`, ton softphone sonnera à chaque contact.
6. Pour de vrais numéros : remplis la partie « fournisseur SIP » de `pjsip.conf` avec les infos de ton opérateur VoIP.

Si la plateforme tourne dans Docker et Asterisk sur la machine hôte : `AMI_HOTE=host.docker.internal`.

## Démo dans le navigateur (portfolio)

N'importe qui peut parler à l'IA **depuis son navigateur**, avec son micro, sans téléphone :

- **Page de démo publique** : http://localhost:8000/demo.html, avec toutes les assistantes cochées
  « Démo publique » dans l'espace admin. Boutons « Appeler » (l'IA répond) et « Être appelé·e » (l'IA appelle).
  Transcription en direct, puis résumé à la fin. Le visiteur qui a un casque peut couper la parole à l'IA.
- **Dans l'espace client** : onglet Tester → « 🎙️ Appel vocal ».
- Protections : 3 appels navigateur en même temps au maximum, 3 minutes par appel de démo (réglable dans `.env`).

**Données de démonstration** (3 entreprises avec appels, résumés et contacts, mot de passe `demo1234`) :
```
cd backend
python -m app.demo
```
Comptes : `cabinet@demo.ma` (répond et appelle), `agence@demo.ma` (appelle), `restaurant@demo.ma` (répond).

**Mettre la démo en ligne gratuitement** (lien public en https, nécessaire pour le micro) :
```
winget install --id Cloudflare.cloudflared
cloudflared tunnel --url http://localhost:8000
```
La commande affiche une adresse `https://...trycloudflare.com` : envoie-la (ajoute `/demo.html`).
Elle fonctionne tant que la commande et le serveur tournent sur ton PC.
Pour un lien permanent : serveur gratuit Oracle Cloud (Always Free) + `docker compose up -d`.

## Base de connaissances (RAG gratuit)

Onglet **Connaissances** de l'espace client : le client y met autant d'informations qu'il veut
(FAQ, tarifs, accès, procédures), à la main ou en **important un document** (.txt, .md, .pdf).

- **Pendant l'appel**, à chaque question, la plateforme retrouve les 3 passages les plus utiles
  (algorithme BM25, comme un moteur de recherche, avec synonymes français : « me garer » trouve « parking »)
  et les donne à l'IA. Gratuit, instantané, sans service externe (`backend/app/connaissances.py`).
- **Questions sans réponse** : si l'information n'existe nulle part, l'IA ne l'invente pas. Elle dit qu'elle transmet
  la question, qui apparaît dans l'onglet Connaissances. Le client écrit la réponse une fois : elle devient une fiche,
  et l'IA saura répondre la prochaine fois. L'IA s'améliore avec l'usage.
- **Tester la recherche** : on tape une question et on voit exactement ce que l'IA trouvera.

## Rendez-vous et Google Agenda

Onglet **Rendez-vous** de l'espace client : jours et horaires d'ouverture, durée d'un rendez-vous, rappel la veille.
Pendant l'appel, l'IA ne propose **que des créneaux libres**, réserve, puis confirme à voix haute.

- **Rappel au cabinet** : événement dans son Google Agenda, avec notification 1 h avant et e-mail la veille.
- **Rappel au client** : la veille, l'IA l'appelle automatiquement pour confirmer (il peut aussi déplacer ou annuler).
  Nécessite que l'IA puisse appeler (mode « Les deux » ou « Appelle des contacts »).
- Sans Google, tout fonctionne quand même : les rendez-vous sont enregistrés dans la plateforme.

**Relier la plateforme à Google (une seule fois, gratuit, avec un compte Gmail personnel)**
1. Va sur https://console.cloud.google.com et crée un projet (ex. « assistante-ia »).
2. Menu → **API et services** → **Bibliothèque** → cherche **Google Calendar API** → **Activer**.
3. Menu → **IAM et administration** → **Comptes de service** → **Créer un compte de service**
   (nom : « assistante-ia », aucun rôle à ajouter) → **OK**.
4. Clique sur le compte créé → onglet **Clés** → **Ajouter une clé** → **Créer une clé** → **JSON**.
   Un fichier se télécharge : renomme-le `google.json` et mets-le dans `C:\Projets\plateforme\backend\`.
5. Dans `.env` : `GOOGLE_COMPTE_SERVICE=google.json`, puis relance le serveur.

**Chaque client relie ensuite son agenda** depuis l'onglet Rendez-vous (les étapes y sont affichées) :
partager son agenda avec l'adresse du compte de service, coller l'ID de l'agenda, « Tester la connexion ».

⚠️ `google.json` et `.env` sont des secrets : ne les envoie à personne (ils sont exclus de GitHub par `.gitignore`).

## Version gratuite « pro » (recommandée)

Trois services gratuits remplacent les moteurs de ton PC : la conversation devient bien plus naturelle et rapide.

| Rôle | Service gratuit | Avantage |
|---|---|---|
| Oreilles | Groq, Whisper Large v3 Turbo | comprend beaucoup mieux, en une fraction de seconde |
| Cerveau | Groq, gpt-oss-120b, puis gpt-oss-20b et Qwen 3.8 si un quota est atteint (+ Mistral en secours) | bien plus intelligent, répond en moins d'une seconde |
| Voix | Voix neuronales Microsoft Edge | voix humaines, 8 voix françaises au choix |

1. Crée une clé gratuite sur https://console.groq.com/keys (connexion Google possible, sans carte bancaire).
2. Dans `.env` : `STT_MOTEUR=groq`, `LLM_MOTEUR=groq`, `TTS_MOTEUR=edge`, `GROQ_CLE=ta_cle`.
3. `pip install -r requirements.txt` puis relance le serveur.
4. Dans le tableau de bord (onglet Scénario du client) : choisis la voix et clique sur « Écouter ».

**Couper la parole** : comme avec un humain, l'appelant peut interrompre l'IA ; elle se tait et l'écoute.
Avec des haut-parleurs (sans casque), le micro capte la voix de l'IA : mets `INTERRUPTION=false` pour tester.

Limites : le palier gratuit de Groq est limité par jour (largement assez pour des démonstrations).
Les voix Edge passent par un service Microsoft non officiel : parfait pour un portfolio,
mais pour des clients payants, prévoir un service de voix officiel.

## Améliorer la compréhension et la voix

- **Mots importants** (onglet Scénario du client) : noms, lieux, produits que les gens vont dire.
  La reconnaissance vocale les comprend mieux.
- **Choisir une voix plus chaleureuse** : depuis le venv du backend, lance
  ```
  cd outils
  python comparer_voix.py
  ```
  Le script fait écouter toutes les voix françaises gratuites (réglage normal puis chaleureux, en qualité téléphone)
  et affiche les lignes à copier dans `.env` pour celle que tu préfères. Relance ensuite le serveur.
- **Comprendre encore mieux** : `MODELE_WHISPER=medium` dans `.env` (plus précis, mais plus lent sur un PC sans carte graphique).
- **Répondre plus vite** : `SILENCE_FIN=0.6` (l'IA attend moins avant de répondre, mais risque de couper la parole).

## Changer de moteur d'IA

Chaque moteur respecte une interface simple (`backend/app/voix/base.py`).
Pour passer à une API payante (ex. une meilleure voix), écris une classe dans `app/voix/`,
ajoute-la dans `MOTEURS` (`app/voix/fabrique.py`) et change `STT_MOTEUR`, `LLM_MOTEUR` ou `TTS_MOTEUR` dans `.env`.

## Lancer les tests

```
cd backend
pip install pytest httpx
python -m pytest -q
```

## Limites actuelles (prochaines étapes)

- Pas encore de facturation des clients.
- Le transfert vers un humain (Asterisk) est prévu dans `extensions.conf` mais n'a pas encore été testé sur une vraie ligne.
- Un créneau = un rendez-vous (pas encore de gestion de plusieurs praticiens ou salles en parallèle).
- Darija : la reconnaissance vocale (Whisper) comprend moins bien la darija que le français. À tester sur de vrais appels.
- « Apprendre de mon site » lit les pages HTML classiques ; un site entièrement construit en JavaScript peut ne rien donner.
- Les commandes à confirmer s'importent par copier-coller (pas encore de connexion directe à Shopify ou YouCan).
- Les tables sont créées automatiquement ; pour faire évoluer la base en production, ajouter Alembic.
  (Les nouvelles colonnes sont déjà ajoutées automatiquement au démarrage, sans perdre les données.)
- Les horaires d'appels sortants s'appliquent tous les jours (pas encore d'exclusion du week-end).
