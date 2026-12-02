"""Carga esquema, logica y datos en una base PostgreSQL EXTERNA (por ejemplo Supabase).
Con Docker no hace falta: el contenedor de la base ejecuta ./sql automaticamente.

Uso:  DATABASE_URL=postgresql://... python scripts/init_db.py
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "app" / "src"))
from db import get_conn  # noqa: E402

ARCHIVOS = sorted((RAIZ / "sql").glob("*.sql"))   # 01_schema ... 06_seed, en orden


def run_init():
    with get_conn() as conn:
        with conn.cursor() as cur:
            for ruta in ARCHIVOS:
                print(f"Ejecutando {ruta.name}...")
                cur.execute(ruta.read_text(encoding="utf-8"))
        conn.commit()
    print("Listo. Entra con valentina@demo.com / demo123")


if __name__ == "__main__":
    run_init()
