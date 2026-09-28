from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import reglages

_options = {"check_same_thread": False} if reglages.database_url.startswith("sqlite") else {}
moteur_bdd = create_engine(reglages.database_url, connect_args=_options, pool_pre_ping=True)
SessionLocale = sessionmaker(moteur_bdd, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocale()
    try:
        yield db
    finally:
        db.close()


def mettre_a_jour_tables():
    """Crée les tables manquantes et ajoute les nouvelles colonnes aux tables existantes,
    pour garder les données quand la plateforme évolue."""
    Base.metadata.create_all(moteur_bdd)
    existantes = inspect(moteur_bdd)
    with moteur_bdd.begin() as cx:
        for table in Base.metadata.sorted_tables:
            noms = {c["name"] for c in existantes.get_columns(table.name)}
            for col in table.columns:
                if col.name in noms:
                    continue
                type_sql = col.type.compile(dialect=moteur_bdd.dialect)
                defaut = ""
                if col.server_default is not None and isinstance(col.server_default.arg, str):
                    valeur = col.server_default.arg.replace("'", "''")
                    defaut = f" NOT NULL DEFAULT '{valeur}'"
                cx.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {type_sql}{defaut}'))
