"""Inicializa la base de datos PostgreSQL ejecutando esquema, lógica programable y seed.
Uso: python init_db.py
Variable de entorno: DATABASE_URL (por defecto postgresql://redpro:redpro@localhost:5432/redpro)
"""
from pathlib import Path
from db import get_conn

SQL_FILES = [
    Path("sql/01_schema.sql"),
    Path("sql/02_programable.sql"),
    Path("sql/03_seed.sql"),
]


def run_init():
    with get_conn() as conn:
        with conn.cursor() as cur:
            for path in SQL_FILES:
                print(f"Ejecutando {path}...")
                cur.execute(path.read_text(encoding="utf-8"))
        conn.commit()
    print("Listo. Base de datos PostgreSQL inicializada. Entra con valentina@demo.com / demo123")


if __name__ == "__main__":
    run_init()
