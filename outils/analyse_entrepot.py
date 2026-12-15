"""Analyse en SQL de l'entrepôt de données exporté par la plateforme (schéma en étoile).

Usage :
    pip install duckdb
    python outils/analyse_entrepot.py entrepot-plateforme.zip
"""

import sys
import tempfile
import zipfile
from pathlib import Path

import duckdb

REQUETES = {
    "Performance par secteur": """
        SELECT c.secteur,
               count(*) AS appels,
               round(100.0 * avg(CASE WHEN f.resultat = 'rdv_pris' THEN 1 ELSE 0 END), 1) AS taux_rdv_pct,
               round(avg(f.duree_secondes) / 60, 1) AS duree_moy_min,
               round(100.0 * avg(CASE WHEN f.langue = 'ar' THEN 1 ELSE 0 END), 1) AS darija_pct
        FROM fait_appels f JOIN dim_client c USING (client_id)
        GROUP BY c.secteur ORDER BY appels DESC""",
    "Appels reçus par jour de la semaine": """
        SELECT d.nom_jour, count(*) AS appels_recus
        FROM fait_appels f JOIN dim_date d USING (date_id)
        WHERE f.sens = 'recu'
        GROUP BY d.nom_jour, d.jour_semaine ORDER BY d.jour_semaine""",
    "Heures de pointe (appels reçus)": """
        SELECT heure, count(*) AS appels, repeat('█', (count(*) / 3)::INT) AS volume
        FROM fait_appels WHERE sens = 'recu'
        GROUP BY heure ORDER BY heure""",
    "Humeur des interlocuteurs par résultat": """
        SELECT resultat,
               count(*) AS appels,
               round(100.0 * avg(CASE WHEN sentiment = 'positif' THEN 1 ELSE 0 END), 1) AS satisfaits_pct
        FROM fait_appels WHERE resultat <> ''
        GROUP BY resultat ORDER BY appels DESC""",
}


def main(chemin_zip: str):
    with tempfile.TemporaryDirectory() as dossier:
        zipfile.ZipFile(chemin_zip).extractall(dossier)
        con = duckdb.connect()
        for table in ("fait_appels", "fait_rendez_vous", "dim_date", "dim_client"):
            con.execute(f"CREATE VIEW {table} AS SELECT * FROM read_csv_auto('{Path(dossier) / (table + '.csv')}')")
        for titre, requete in REQUETES.items():
            print(f"\n=== {titre} ===")
            print(con.sql(requete))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
