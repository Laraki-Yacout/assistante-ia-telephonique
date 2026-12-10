# Assistante IA téléphonique — plateforme SaaS multi-clients

> Une assistante vocale qui **décroche le téléphone, comprend, répond, prend les rendez-vous, confirme les commandes
> et rappelle les clients**, comme une vraie secrétaire. Elle parle **français, darija et anglais**.
> Chaque entreprise cliente a la sienne. 100 % avec des services gratuits.

![Tests](https://github.com/Laraki-Yacout/assistante-ia-telephonique/actions/workflows/tests.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688)
![Licence](https://img.shields.io/badge/licence-MIT-green)

![Démo publique](docs/captures/demo.png)

## Ce que ça fait

| | |
|---|---|
| 🇲🇦 **Darija, français, anglais** | Elle détecte la langue à chaque phrase, répond dans la même et prend une voix marocaine pour la darija. |
| 📦 **Confirme les commandes e-commerce** | Paiement à la livraison : elle appelle chaque client avant l'envoi. Résultat noté (confirmée, modifiée, annulée et pourquoi) : moins de colis refusés. |
| 🌐 **Apprend du site web** | On donne l'adresse du site : elle lit les pages utiles (tarifs, services, contact) et s'en sert pour répondre. |
| 💰 **Valeur générée en dirhams** | Appels pris pendant la fermeture, heures économisées, chiffre d'affaires obtenu, colis refusés évités. |
| 📞 **Reçoit et passe des appels** | Pour chaque client, l'admin choisit : l'IA répond, l'IA appelle une liste de contacts, ou les deux. |
| 🗣️ **Conversation naturelle** | Réponse en moins d'une seconde, voix neuronale, on peut lui couper la parole, elle relance si on ne dit rien et fait répéter si elle a mal entendu. |
| 📅 **Prend les rendez-vous** | Ne propose que des créneaux libres (horaires + Google Agenda), réserve, confirme, puis **rappelle le client la veille** pour confirmer, déplacer ou annuler. |
| 📚 **Base de connaissances (RAG)** | Le client importe sa FAQ ou un PDF. Recherche BM25 avec synonymes français. Si l'IA ne sait pas, elle n'invente pas : la question remonte au client, sa réponse devient une fiche. |
| 🙋 **Transfert vers un humain** | Si la personne le demande ou si l'IA ne comprend pas, l'appel est transféré au numéro de l'entreprise. |
| 🔔 **Notifications** | Résumé de chaque appel par e-mail et sur Telegram. |
| 📊 **Statistiques** | Chaque appel est classé automatiquement (motif, humeur, résultat) : heures de pointe, taux de rendez-vous, satisfaction, export CSV. |
| 🏢 **Multi-clients** | L'administrateur crée les entreprises, choisit ce que fait l'IA pour chacune et peut ouvrir l'espace de n'importe laquelle. |
| 🌐 **Démo dans le navigateur** | N'importe qui peut appeler les assistantes avec son micro, sans téléphone. |
| 👀 **Suivi en direct** | Les appels en cours apparaissent en direct, avec la conversation qui s'écrit. |
| ✨ **Prête en 2 minutes** | Modèles de scénarios par métier, installation et lancement en un double-clic. |

Pourquoi ces choix : voir l'[étude de marché](docs/ETUDE_DE_MARCHE.md).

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

## Architecture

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
        S --> STT[Oreilles<br/>Groq Whisper<br/>détection de la langue]
        S --> LLM[Cerveau<br/>gpt-oss-120b, rotation des modèles<br/>+ Mistral en secours]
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
```

**Ce qui se passe pendant un appel :** l'audio arrive en continu, un détecteur de parole repère la fin de la phrase,
Whisper la transcrit, le cerveau répond **en flux** : chaque phrase est transformée en voix pendant que la suivante
s'écrit, donc l'IA commence à parler très vite. Le cerveau déclenche des actions avec des codes
(`[RDV: …]`, `[TRANSFERT]`, `[QUESTION: …]`, `[FIN]`) que la plateforme exécute et retire du texte parlé.
À la fin, l'appel est résumé et classé, puis le client est notifié.

Le prompt système suit les bonnes pratiques des agents vocaux (Vapi, ElevenLabs, OpenAI) :
voir [docs/PROMPTS.md](docs/PROMPTS.md).

## Technologies

- **Backend** : Python, FastAPI, SQLAlchemy 2, WebSocket, asyncio, JWT + bcrypt
- **IA (gratuite, interchangeable)** : Groq (Whisper Large v3 Turbo ; gpt-oss-120b, gpt-oss-20b et Qwen 3.8 en rotation selon les quotas), Mistral en secours, voix Edge ;
  en local : faster-whisper, Ollama, Piper
- **Téléphonie** : Asterisk (AudioSocket, AMI, PJSIP)
- **Données** : SQLite / PostgreSQL, recherche BM25 maison, statistiques et exports CSV
- **Intégrations** : Google Agenda (compte de service), SMTP, bot Telegram
- **Front** : HTML/JS sans framework, AudioWorklet (micro 16 kHz), graphiques SVG
- **Qualité** : 31 tests automatiques (dont 6 de sécurité) (appels de bout en bout avec moteurs simulés), GitHub Actions, Docker Compose

## Essayer en 2 minutes

**Sous Windows :** double-clique sur `installer.bat` (une seule fois), puis sur `lancer.bat`.
Le navigateur s'ouvre tout seul. `mettre_en_ligne.bat` donne un lien public gratuit pour montrer la démo.

**Ou en ligne de commande :**

```bash
git clone https://github.com/Laraki-Yacout/assistante-ia-telephonique.git
cd assistante-ia-telephonique
cp .env.example .env               # puis mets ta clé gratuite GROQ_CLE (console.groq.com)
cd backend
python -m venv venv && source venv/bin/activate      # Windows : venv\Scripts\activate
pip install -r requirements.txt
python -m app.demo                 # 3 entreprises de démonstration
uvicorn app.main:app --port 8000
```

- Démo publique : http://localhost:8000/demo.html
- Accueil public (démo, espace entreprise) : http://localhost:8000
- Administration (adresse non affichée sur le site) : http://localhost:8000/espace?admin,
  avec l'`ADMIN_EMAIL` et l'`ADMIN_MOT_DE_PASSE` que tu choisis dans `.env`
- Espace entreprise : mot de passe `demo1234` pour tous les comptes de démo :
  `cabinet@demo.ma` (cabinet dentaire), `boutique@demo.ma` (e-commerce), `restaurant@demo.ma`, `agence@demo.ma`

Installation complète (Asterisk, Google Agenda, Telegram, mise en ligne) : [docs/GUIDE.md](docs/GUIDE.md).

## Structure

```
backend/app/
├── telephonie/      session d'appel, AudioSocket, WebSocket navigateur, appels sortants
├── voix/            moteurs interchangeables (STT, LLM, TTS) avec secours automatique
├── agenda/          créneaux libres, réservations, rappels, Google Agenda
├── routes/          API : auth, admin, client, statistiques, paramètres, Asterisk
├── conversation.py  prompt système, codes d'action, découpage en phrases, analyse des appels
├── langues.py       darija / français / anglais : détection, voix, phrases toutes faites
├── site_web.py      lecture du site web de l'entreprise
├── connaissances.py base de connaissances (BM25 + synonymes)
└── notifications.py e-mail et Telegram
backend/dashboard/   tableau de bord, page de démo, module d'appel navigateur
backend/tests/       tests de bout en bout
asterisk/            configuration Asterisk
```

## Sécurité

Mots de passe chiffrés (bcrypt), blocage des essais en série, isolation stricte entre clients, en-têtes de sécurité (CSP),
protection contre la falsification de requêtes internes (SSRF) et les formules piégées dans les exports.
Aucune faille connue dans les dépendances (pip-audit). Détails et points de vigilance : [docs/SECURITE.md](docs/SECURITE.md).

## Tests

```bash
cd backend
pip install pytest httpx
python -m pytest -q
```

Les tests simulent les moteurs d'IA : ils vérifient un vrai déroulé d'appel (téléphone et navigateur),
la prise et le rappel de rendez-vous, l'interruption, le transfert, la base de connaissances, les statistiques
et la sécurité, sans clé ni réseau.

## Licence

MIT. Projet réalisé par **Yacout Laraki** (master Big Data & Cloud Computing).
