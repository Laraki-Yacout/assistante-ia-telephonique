# Données : entrepôt en schéma en étoile

Chaque appel est classé automatiquement à la fin de la conversation : motif, humeur, résultat et langue.
La plateforme exporte ces données en **schéma en étoile** (tables de faits et de dimensions), le format
standard de la Business Intelligence. On peut l'ouvrir directement dans Power BI, Excel, DuckDB ou un entrepôt cloud.

- **Une entreprise** : onglet Statistiques, bouton « Power BI (zip) » (`GET /api/moi/export/entrepot.zip`).
- **Toute la plateforme** (administrateur) : bouton « Données de la plateforme » (`GET /api/admin/export/entrepot.zip`).
  Cet export permet de comparer les secteurs entre eux.

## Modèle

```mermaid
erDiagram
    dim_date ||--o{ fait_appels : "date_id"
    dim_client ||--o{ fait_appels : "client_id"
    dim_date ||--o{ fait_rendez_vous : "date_id"
    dim_client ||--o{ fait_rendez_vous : "client_id"

    fait_appels {
        int appel_id PK
        int date_id FK
        int heure
        int client_id FK
        string sens "recu / emis"
        int duree_secondes
        string motif "classé par l'IA"
        string sentiment "positif / neutre / negatif"
        string resultat "rdv_pris, information, transfere..."
        string langue "fr / ar / en"
        int transfere "0 / 1"
    }
    fait_rendez_vous {
        int rdv_id PK
        int date_id FK
        int client_id FK
        string origine "appel reçu, appel émis, navigateur..."
        string statut
        string rappel "confirmé, déplacé, sans réponse..."
        int delai_reservation_jours
    }
    dim_date {
        int date_id PK "AAAAMMJJ"
        date date
        int annee
        int mois
        string nom_mois
        int jour_semaine
        string nom_jour
        int semaine
        int est_weekend
    }
    dim_client {
        int client_id PK
        string nom
        string secteur
        string mode
        int multilingue
    }
```

Le calendrier est continu, sans trou, du premier au dernier jour. Les clés sont vérifiées par les tests automatiques :
chaque fait renvoie à une date et à un client existants, et un client ne reçoit jamais les données d'un autre.

## Analyse en SQL avec DuckDB

```bash
pip install duckdb
python outils/analyse_entrepot.py entrepot-plateforme.zip
```

Résultat sur les données de démonstration (4 entreprises fictives, 30 jours) :

| secteur | appels | taux de RDV | durée moyenne | part de darija |
|---|---|---|---|---|
| e-commerce | 170 | 0 % (on y confirme des commandes) | 1,8 min | 71,8 % |
| santé | 141 | 63,8 % | 2,5 min | 16,3 % |
| restaurant | 127 | 67,7 % | 2,4 min | 27,6 % |
| immobilier | 64 | 28,1 % | 2,2 min | 0 % |

## Mesures Power BI (DAX)

```
Appels = COUNTROWS(fait_appels)
Taux RDV = DIVIDE(CALCULATE([Appels], fait_appels[resultat] = "rdv_pris"), [Appels])
Durée moyenne (min) = AVERAGE(fait_appels[duree_secondes]) / 60
Part darija = DIVIDE(CALCULATE([Appels], fait_appels[langue] = "ar"), [Appels])
Appels hors week-end = CALCULATE([Appels], dim_date[est_weekend] = 0)
```

## Pour aller plus loin

- Charger l'export tous les jours dans un entrepôt cloud (BigQuery, Snowflake) avec une tâche planifiée.
- Ajouter une dimension « motif » normalisée : les motifs sont aujourd'hui du texte court classé par l'IA.
