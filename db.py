"""Capa de acceso a PostgreSQL para RedPro usando psycopg 3."""
import os
import psycopg
from psycopg.rows import dict_row


def get_database_url():
    url = os.getenv("DATABASE_URL", "postgresql://redpro:redpro@localhost:5432/redpro")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def get_conn():
    return psycopg.connect(get_database_url(), row_factory=dict_row)


def q(sql, params=None):
    """Consulta de lectura: devuelve una lista de diccionarios."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or {})
            return cur.fetchall()


def q1(sql, params=None):
    """Consulta de lectura que devuelve una sola fila (o None)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or {})
            return cur.fetchone()


def x(sql, params=None):
    """Escritura o llamada a procedimiento (INSERT, UPDATE, DELETE, CALL)."""
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params or {})
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def x_ret(sql, params=None):
    """Escritura o procedimiento que retorna una fila (RETURNING / OUT)."""
    with get_conn() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params or {})
                row = cur.fetchone()
            conn.commit()
            return row
        except Exception:
            conn.rollback()
            raise


def healthcheck():
    row = q1("SELECT 1 AS ok")
    return bool(row and row.get("ok") == 1)
