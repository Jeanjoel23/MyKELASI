"""Copy the local SQLite data into an empty Supabase PostgreSQL database."""
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, select, text

load_dotenv()

from app import app, db


def migrate():
    with app.app_context():
        source_path = Path(app.instance_path) / "mykelasi.db"
        if not source_path.is_file():
            raise SystemExit(f"Base SQLite introuvable : {source_path}")

        target_engine = db.engine
        if target_engine.dialect.name != "postgresql":
            raise SystemExit("Configurez SUPABASE_DB_URL vers Supabase avant de migrer.")

        source_engine = create_engine(f"sqlite:///{source_path.as_posix()}")
        source_tables = set(inspect(source_engine).get_table_names())
        tables = [table for table in db.metadata.sorted_tables if table.name in source_tables]

        with source_engine.connect() as source, target_engine.begin() as target:
            for table in tables:
                count = target.execute(
                    select(db.func.count()).select_from(table)
                ).scalar_one()
                if count:
                    raise SystemExit(
                        f"La table Supabase « {table.name} » contient déjà des données. "
                        "Migration arrêtée pour éviter de les écraser."
                    )

            transferred = {}
            for table in tables:
                rows = source.execute(select(table)).mappings().all()
                if rows:
                    target.execute(table.insert(), [dict(row) for row in rows])
                transferred[table.name] = len(rows)

            for table in tables:
                keys = list(table.primary_key.columns)
                if len(keys) != 1 or not isinstance(keys[0].type, db.Integer):
                    continue
                key = keys[0]
                maximum = target.execute(select(db.func.max(key))).scalar_one()
                if maximum is None:
                    continue
                sequence = target.execute(
                    text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
                    {"table_name": table.name, "column_name": key.name},
                ).scalar_one()
                if sequence:
                    target.execute(
                        text("SELECT setval(CAST(:sequence_name AS regclass), :maximum, true)"),
                        {"sequence_name": sequence, "maximum": maximum},
                    )

        source_engine.dispose()
        total = sum(transferred.values())
        print(f"Migration terminée : {total} lignes transférées.")
        for table_name, count in transferred.items():
            if count:
                print(f"  {table_name}: {count}")


if __name__ == "__main__":
    migrate()
