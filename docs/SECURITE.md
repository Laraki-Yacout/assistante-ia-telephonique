# Sécurité

Audit réalisé en deux temps :
1. relecture du code, analyse automatique (Bandit) et recherche de failles connues dans les dépendances (pip-audit) ;
2. test d'intrusion : j'ai écrit un script qui a attaqué une copie de la plateforme en marche, puis j'ai tenté des injections de code dans le navigateur.

## Résultat

| Vérification | Résultat |
|---|---|
| Failles connues dans les dépendances (pip-audit) | aucune |
| Analyse du code (Bandit) | aucune faille grave ; 2 alertes moyennes examinées, corrigées ou sans risque |
| Tests de sécurité automatiques | 6 tests, tous réussis (32 tests au total) |
| Test d'intrusion | 19 attaques essayées, toutes bloquées (détail ci-dessous) |

## Test d'intrusion

| Attaque essayée | Résultat |
|---|---|
| Jeton falsifié : signature « none », clés d'exemple, signature modifiée | bloquée (401) |
| Modifier son rôle en « admin » dans son propre jeton | bloquée |
| Client qui appelle l'administration ou ouvre l'espace d'un autre | bloquée (403) |
| Force brute sur le mot de passe admin | bloquée après 5 essais (429). Le vrai admin peut toujours se connecter depuis une autre adresse |
| Injection SQL dans la connexion | bloquée |
| Deviner quels comptes existent grâce au temps de réponse | bloquée (même durée : 0,24 s) |
| Lire les appels, annuler les rendez-vous, traiter les questions d'un autre client | bloquée (404) |
| Télécharger `.env`, la base, le code, `.git` ou la documentation de l'API | bloquée (rien d'accessible) |
| Utiliser les routes d'Asterisk sans la clé | bloquée (403) |
| Saturer la mémoire avec un envoi de 50 Mo, ou de 14 Mo par morceaux | bloquée (refusé à 12 Mo) |
| SSRF : 11 adresses internes (127.0.0.1, ::1, 169.254.169.254, IP en décimal, file://…) | toutes refusées |
| XSS stocké dans un contact, une fiche, le nom de l'assistante | aucun code exécuté dans le navigateur |
| Formule piégée dans l'export Excel | neutralisée |
| Mot de passe de 10 000 caractères | refusé sans planter |

## Ce qui protège la plateforme

| Risque | Protection |
|---|---|
| Vol de mot de passe | Mots de passe chiffrés avec bcrypt, 8 caractères minimum |
| Essais de mots de passe en série | 5 échecs en 10 minutes, puis blocage. Le blocage vise l'adresse du visiteur réel, même derrière le tunnel Cloudflare |
| Faux jeton de connexion | Jetons signés (JWT HS256, 24 h). Si `CLE_SECRETE` est vide ou laissée à l'exemple, une clé aléatoire est créée automatiquement |
| Administration avec un mot de passe d'exemple | Connexion refusée tant que `ADMIN_MOT_DE_PASSE` vaut l'exemple ou fait moins de 8 caractères |
| Un client qui lit les données d'un autre | Chaque fiche, contact, appel, rendez-vous et question est vérifié comme appartenant au client connecté (testé) |
| Routes d'Asterisk | Protégées par `CLE_INTERNE`. Avec la clé d'exemple, elles ne répondent qu'à la machine elle-même, jamais via internet |
| Flux audio des appels (AudioSocket) | Écoute seulement sur la machine (127.0.0.1). Un appel n'est accepté que s'il a été préparé juste avant (identifiant aléatoire) |
| Code malveillant dans les textes (XSS) | Tout texte venant des appelants, de l'IA ou des clients est échappé avant affichage. Une politique de sécurité du contenu (CSP) bloque les scripts d'autres sites |
| Affichage du site dans un autre site (clickjacking) | `X-Frame-Options: DENY` et `frame-ancestors 'none'` |
| « Apprendre de mon site » détourné vers le réseau interne (SSRF) | Adresses internes refusées, chaque redirection revérifiée, pages limitées à 2 Mo |
| Formules piégées dans les exports Excel | Les cellules qui commencent par `=`, `+`, `-` ou `@` sont neutralisées |
| Abus de la page de démo publique | 3 appels en même temps au total, 1 par visiteur, 12 par heure et par visiteur, 3 minutes maximum |
| Fichiers trop gros | Toute requête limitée à 12 Mo, import de fichier à 10 Mo |
| Jeton de connexion visible dans les journaux | L'appel vocal de test utilise un ticket à usage unique valable 60 s, jamais le jeton |
| Épuiser les quotas gratuits d'IA | Par client : 40 messages de test et 30 écoutes de voix par 5 min, 30 imports par heure |
| Appelant qui manipule l'IA pour réserver ou spammer | 3 réservations et 5 questions maximum par appel |
| Carte complète de l'API offerte aux attaquants | `/docs` désactivé (à activer avec `DOCS_API=true`) |
| Deviner un code de liaison Telegram | Code de 40 bits signé avec la clé secrète |
| Secrets publiés par erreur | `.env`, `google.json`, `.cle_secrete` et les bases de données sont exclus de Git |
| Injection SQL | Toutes les requêtes passent par l'ORM SQLAlchemy, aucune requête construite à la main |

## Points de vigilance avant de vendre à de vrais clients

1. Héberger derrière HTTPS : c'est déjà le cas avec le tunnel Cloudflare ou un hébergeur.
2. Changer les valeurs d'exemple de `.env` : `ADMIN_MOT_DE_PASSE`, `CLE_INTERNE` et `AMI_SECRET` si Asterisk est utilisé.
3. Données personnelles (loi 09-08, CNDP au Maroc) :
   - prévenir les appelants que l'appel est traité par une IA et enregistré ;
   - prévoir une durée de conservation ;
   - prévoir la suppression sur demande.
4. Le jeton de connexion est gardé dans le navigateur (localStorage). Si un jour du code externe est ajouté aux pages, il faudra passer à des cookies `HttpOnly`.
5. Les limites de fréquence sont gardées en mémoire. Avec plusieurs serveurs, il faudra les partager, par exemple avec Redis.
6. « Apprendre de mon site » vérifie l'adresse avant chaque page. Une attaque très avancée par changement de DNS reste théoriquement possible. Sur un serveur en production, ajouter un pare-feu sortant.
7. Comme tout assistant IA, un appelant peut essayer de manipuler l'IA par la parole. Les règles du prompt et les codes d'action limitent ce qu'elle peut faire : réserver un créneau libre, transférer, prendre un message. Elle n'a accès à aucune donnée d'autres clients.
