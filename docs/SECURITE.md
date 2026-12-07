# Sécurité

Audit réalisé sur la plateforme. Il a combiné une relecture du code, l'outil d'analyse Bandit,
pip-audit pour les failles connues des dépendances, et des tests automatiques qui attaquent la plateforme.

## Résultat

| Vérification | Résultat |
|---|---|
| Failles connues dans les dépendances (pip-audit) | aucune |
| Analyse du code (Bandit) | aucune faille grave ; 2 alertes moyennes examinées, corrigées ou sans risque |
| Tests de sécurité automatiques | 5 tests, tous réussis (28 tests au total) |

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
| Fichiers trop gros | Import limité à 10 Mo |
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
