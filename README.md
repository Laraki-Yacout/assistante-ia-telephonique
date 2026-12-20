# Assistante IA téléphonique

Projet personnel réalisé pendant mon master Big Data & Cloud Computing.

L'idée de départ : beaucoup de petites entreprises au Maroc (cabinets, restaurants, boutiques en ligne) ratent des appels
parce que personne n'est disponible pour décrocher. J'ai voulu construire une assistante vocale qui répond à leur place,
prend les rendez-vous, confirme les commandes et rappelle les clients, en français, en darija et en anglais.
Chaque entreprise a son propre espace, et tout tourne avec des services gratuits.

> **In English:** a multi-tenant voice assistant that answers and places phone calls for small businesses
> (bookings, order confirmation for cash-on-delivery shops, FAQ answers, reminder calls), in French, Moroccan Darija
> and English. Python/FastAPI, Asterisk, real-time speech pipeline (Whisper, LLM, neural TTS) on free tiers,
> star-schema data export for Power BI, CI/CD with GitHub Actions and Docker images on GHCR.

![Tests](https://github.com/Laraki-Yacout/assistante-ia-telephonique/actions/workflows/tests.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688)
![Licence](https://img.shields.io/badge/licence-MIT-green)

![Visite de la plateforme](docs/visite.gif)

## Ce que fait l'assistante

- **Elle parle darija, français et anglais.** La langue est détectée à chaque phrase et elle répond dans la même,
  avec une voix marocaine pour la darija.
- **Elle confirme les commandes des boutiques en ligne.** Avec le paiement à la livraison, beaucoup de colis sont refusés.
  Elle appelle chaque client avant l'envoi et note le résultat (confirmée, modifiée, annulée et pourquoi).
- **Elle prend les rendez-vous.** Elle ne propose que des créneaux libres (horaires + Google Agenda), réserve,
  puis rappelle le client la veille pour confirmer, déplacer ou annuler.
- **Elle répond aux questions** à partir d'une base de connaissances (FAQ, PDF, ou le site web de l'entreprise qu'elle lit
  toute seule). Quand elle ne sait pas, elle n'invente pas : la question remonte à l'entreprise.
- **Elle passe la main à un humain** si la personne le demande ou si elle ne comprend pas.
- **Elle reçoit et passe des appels.** Pour chaque entreprise, l'administrateur choisit : répondre, appeler une liste
  de contacts, ou les deux.
- **Les appels sont analysés** (motif, humeur, résultat) : statistiques, valeur générée en dirhams,
  export CSV et export pour Power BI.
- **Tout le monde peut l'essayer** depuis le navigateur avec son micro, sans téléphone.

J'ai fait une petite [étude de marché](docs/ETUDE_DE_MARCHE.md) avant de choisir ces fonctions.

## Captures

| Statistiques et valeur générée | Boutique : confirmation des commandes |
|---|---|
| ![Statistiques](docs/captures/statistiques.png) | ![Boutique](docs/captures/boutique.png) |
| **Appel en darija** | **Commandes à confirmer** |
| ![Appels](docs/captures/appels.png) | ![Contacts](docs/captures/contacts.png) |
| **Base de connaissances** | **Rendez-vous** |
| ![Connaissances](docs/captures/connaissances.png) | ![Rendez-vous](docs/captures/rendezvous.png) |
| **Administration (multi-clients)** | **Page d'accueil** |
| ![Administration](docs/captures/admin.png) | ![Accueil](docs/captures/accueil.png) |

## Comment ça marche

```mermaid
flowchart LR
    A[Appelant] -->|ligne téléphonique| F[Opérateur SIP]
    F --> AST[Asterisk]
    N[Visiteur web] -->|micro, WebSocket| API
    AST -->|AudioSocket, audio en direct| API
    AST -->|HTTP : quel client ?| API

    subgraph API [Plateforme FastAPI]
        direction TB
        S[Session d'appel<br/>détection de parole, interruption]
        S --> STT[Transcription<br/>Groq Whisper<br/>détection de la langue]
        S --> LLM[Modèle de langage<br/>gpt-oss-120b, rotation des modèles<br/>+ Mistral en secours]
        S --> TTS[Voix<br/>voix neuronales Edge]
        S --> RAG[Base de connaissances<br/>BM25 + lecture du site web]
        S --> AG[Agenda<br/>créneaux, réservations]
        P[Planificateur<br/>appels sortants, rappels la veille]
    end

    API --> DB[(PostgreSQL / SQLite)]
    AG --> G[Google Agenda]
    API --> NT[E-mail, Telegram]
    P -->|AMI : compose le numéro| AST
    API --> D[Tableau de bord<br/>admin et clients]
    DB --> E[Export en étoile<br/>Power BI, DuckDB]
```

Pendant un appel, l'audio arrive en continu. Un détecteur de parole repère la fin de la phrase, Whisper la transcrit,
puis le modèle répond **en flux** : chaque phrase est transformée en voix pendant que la suivante s'écrit,
ce qui permet de commencer à parler très vite. Le modèle déclenche des actions avec des codes
(`[RDV: …]`, `[TRANSFERT]`, `[QUESTION: …]`, `[FIN]`) que la plateforme exécute et retire du texte parlé.
À la fin, l'appel est résumé et classé, puis l'entreprise est prévenue.

Pour le prompt, je me suis basée sur les guides de Vapi, ElevenLabs et OpenAI : voir [docs/PROMPTS.md](docs/PROMPTS.md).

## Choix techniques

- **Backend** : Python, FastAPI, SQLAlchemy 2, WebSocket, asyncio, JWT + bcrypt
- **Voix et langage (gratuits, interchangeables)** : Groq (Whisper Large v3 Turbo ; gpt-oss-120b, gpt-oss-20b et Qwen 3.8
  en rotation selon les quotas), Mistral en secours, voix Edge. En local : faster-whisper, Ollama, Piper
- **Téléphonie** : Asterisk (AudioSocket, AMI, PJSIP)
- **Données** : SQLite / PostgreSQL, recherche BM25, entrepôt en schéma en étoile (Power BI, DuckDB)
- **Intégrations** : Google Agenda, SMTP, bot Telegram
- **Front** : HTML/CSS/JS sans framework, AudioWorklet (micro 16 kHz), graphiques SVG
- **Qualité** : 32 tests automatiques, analyse de sécurité (Bandit, pip-audit) dans la CI, image Docker publiée sur GHCR

Le plus dur a été la latence : au début, avec les moteurs en local sur mon PC, une réponse prenait plus d'une minute.
En passant sur Groq, en raccourcissant le prompt d'un quart et en envoyant la voix phrase par phrase,
la réponse arrive maintenant en une à deux secondes.
Mesuré sur mon PC (5 questions en français, darija et anglais, 3 phrases à lire) :

| Étape | Temps mesuré |
|---|---|
| Réponse du modèle (gpt-oss-120b sur Groq) | 0,29 s en médiane (0,22 à 0,40 s ; 0,96 s pour la toute première) |
| Voix d'une phrase complète (Edge) | 1,2 s (2,8 s pour la toute première) |

Pendant un appel, la voix est produite phrase par phrase pendant que le modèle continue d'écrire,
donc la personne entend le début de la réponse avant que tout soit prêt.

J'ai aussi dû gérer les quotas gratuits : quand un modèle est saturé ou retiré, la plateforme passe au suivant toute seule.

## Volet données

Les appels sont exportés en **schéma en étoile** (`fait_appels`, `fait_rendez_vous`, `dim_date`, `dim_client`),
prêt pour Power BI. Le script `outils/analyse_entrepot.py` fait les mêmes analyses en SQL avec DuckDB
(performance par secteur, heures de pointe, part de darija…). Détails et mesures DAX : [docs/DONNEES.md](docs/DONNEES.md).

## Essayer

**Sous Windows :** double-clic sur `installer.bat` (une seule fois), puis sur `lancer.bat`.
Le navigateur s'ouvre tout seul. `mettre_en_ligne.bat` donne un lien public gratuit pour montrer la démo.

**En ligne de commande :**

```bash
git clone https://github.com/Laraki-Yacout/assistante-ia-telephonique.git
cd assistante-ia-telephonique
cp .env.example .env               # puis mettre une clé gratuite GROQ_CLE (console.groq.com)
cd backend
python -m venv venv && source venv/bin/activate      # Windows : venv\Scripts\activate
pip install -r requirements.txt
python -m app.demo                 # entreprises de démonstration
uvicorn app.main:app --port 8000
```

**Avec Docker :** `docker run -p 8000:8000 --env-file .env ghcr.io/laraki-yacout/assistante-ia-telephonique`

- Démo publique : http://localhost:8000/demo.html
- Accueil (démo, espace entreprise) : http://localhost:8000
- Administration (pas de lien sur le site) : http://localhost:8000/espace?admin,
  avec l'`ADMIN_EMAIL` et l'`ADMIN_MOT_DE_PASSE` choisis dans `.env`
- Espace entreprise, mot de passe `demo1234` pour tous les comptes de démo :
  `cabinet@demo.ma` (cabinet dentaire), `boutique@demo.ma` (e-commerce), `restaurant@demo.ma`, `agence@demo.ma`

Installation complète (Asterisk, Google Agenda, Telegram, mise en ligne) : [docs/GUIDE.md](docs/GUIDE.md).

## Organisation du code

```
backend/app/
├── telephonie/      session d'appel, AudioSocket, WebSocket navigateur, appels sortants
├── voix/            moteurs interchangeables (transcription, langage, voix) avec secours
├── agenda/          créneaux libres, réservations, rappels, Google Agenda
├── routes/          API : auth, admin, client, statistiques, paramètres, Asterisk
├── conversation.py  prompt système, codes d'action, découpage en phrases, analyse des appels
├── langues.py       darija / français / anglais : détection, voix, phrases toutes faites
├── site_web.py      lecture du site web de l'entreprise
├── connaissances.py base de connaissances (BM25 + synonymes)
├── protection.py    limites anti-abus, tickets d'appel, en-têtes de sécurité
└── notifications.py e-mail et Telegram
backend/dashboard/   tableau de bord, page de démo, module d'appel navigateur
backend/tests/       tests de bout en bout
outils/              simulateur d'appel, comparaison des voix, analyse de l'entrepôt
asterisk/            configuration Asterisk
```

## Sécurité

J'ai fait un audit puis un test d'intrusion sur ma propre plateforme (19 attaques essayées, toutes bloquées) :
mots de passe bcrypt, blocage des essais en série, isolation entre entreprises, tickets d'appel à usage unique,
en-têtes de sécurité (CSP), protection SSRF, formules piégées neutralisées dans les exports.
Détails : [docs/SECURITE.md](docs/SECURITE.md).

## Tests

```bash
cd backend
pip install pytest httpx
python -m pytest -q
```

Les tests simulent les moteurs de voix et de langage : ils vérifient un vrai déroulé d'appel (téléphone et navigateur),
la prise et le rappel de rendez-vous, l'interruption, le transfert, la base de connaissances, les statistiques,
l'export des données et la sécurité, sans clé ni réseau.

## Limites

Je préfère être claire sur ce qui n'est pas encore prouvé :

- La partie Asterisk est configurée et testée avec un simulateur, mais pas encore avec une vraie ligne d'opérateur.
- La darija marche bien en démo, mais je ne l'ai pas testée avec beaucoup de personnes différentes.
  Whisper reste moins bon en darija qu'en français.
- Les tests automatiques simulent les services externes (Groq, Edge, Mistral) : ils vérifient ma logique,
  pas la qualité des modèles.
- Les quotas gratuits limitent le volume (environ 1 000 réponses par jour et par modèle chez Groq).
  Pour de vrais clients, il faudrait passer sur une offre payante.

## Historique

J'ai développé le projet en local sur mon PC à partir de fin septembre 2026,
puis je l'ai publié sur GitHub quand la première version complète était stable.

## Licence

MIT. Projet réalisé par **Yacout Laraki**, étudiante en master Big Data & Cloud Computing.
