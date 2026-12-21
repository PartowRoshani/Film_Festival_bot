
from contextlib import contextmanager
import os
from pathlib import Path

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

SCHEMA = "film_festival"


def connection_settings():
    """Use the instructor's DB_URI (e.g. Neon) or local PG* settings.

    DB_URI takes precedence when it is non-empty.  Keep passwords in the
    untracked .env file, never in Python source or version control.
    """
    db_uri = os.getenv("DB_URI", "").strip()
    if db_uri:
        return {"dsn": db_uri, "connect_timeout": 8}
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "dbname": os.getenv("PGDATABASE", "Film_Festival_DB_Project"),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", ""),
        "connect_timeout": 8,
    }


@contextmanager
def db_connection():
    conn = psycopg2.connect(**connection_settings())
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_schema():
    """Read-only check for exactly the two tables required by this exercise."""
    with db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = %s
              AND table_name IN ('director', 'film')
            ORDER BY table_name
        """, (SCHEMA,))
        tables = [row["table_name"] for row in cur.fetchall()]
        if tables != ["director", "film"]:
            raise RuntimeError(
                "The film_festival.director and film_festival.film tables "
                "were not both found. Run the Phase IV setup on this database."
            )
        cur.execute("SELECT current_database() AS database_name, current_user AS db_user")
        info = dict(cur.fetchone())
    return info


def get_counts():
    with db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT
                (SELECT COUNT(*) FROM film_festival.director) AS director_count,
                (SELECT COUNT(*) FROM film_festival.film) AS film_count
        """)
        return dict(cur.fetchone())


def get_directors(limit=40):
    with db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT director_id, first_name, last_name, nationality
            FROM film_festival.director
            ORDER BY director_id
            LIMIT %s
        """, (limit,))
        return cur.fetchall()


def get_director(director_id):
    with db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT director_id, first_name, last_name
            FROM film_festival.director
            WHERE director_id = %s
        """, (director_id,))
        return cur.fetchone()


FILM_SELECT = """
    SELECT f.film_id, f.title, f.production_year, f.runtime_minutes,
           f.primary_genre, f.production_country, f.director_id,
           d.first_name || ' ' || d.last_name AS director_name
    FROM film_festival.film AS f
    JOIN film_festival.director AS d ON d.director_id = f.director_id
"""


def get_films(limit=25):
    with db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(FILM_SELECT + " ORDER BY f.film_id LIMIT %s", (limit,))
        return cur.fetchall()


def search_films(keyword, limit=25):
    pattern = "%" + keyword.strip() + "%"
    with db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(FILM_SELECT + """
            WHERE f.title ILIKE %s
               OR d.first_name ILIKE %s
               OR d.last_name ILIKE %s
               OR (d.first_name || ' ' || d.last_name) ILIKE %s
            ORDER BY f.title
            LIMIT %s
        """, (pattern, pattern, pattern, pattern, limit))
        return cur.fetchall()


def get_films_by_director(director_id, limit=25):
    with db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(FILM_SELECT + """
            WHERE f.director_id = %s
            ORDER BY f.title
            LIMIT %s
        """, (director_id, limit))
        return cur.fetchall()


def get_director_film_counts(limit=20):
    with db_connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT d.director_id, d.first_name, d.last_name,
                   COUNT(f.film_id) AS film_count
            FROM film_festival.director AS d
            LEFT JOIN film_festival.film AS f ON f.director_id = d.director_id
            GROUP BY d.director_id, d.first_name, d.last_name
            ORDER BY film_count DESC, d.director_id
            LIMIT %s
        """, (limit,))
        return cur.fetchall()


def _sync_identity(cur, table_name, id_column):
    """Fix sequence behind GENERATED BY DEFAULT AS IDENTITY if Phase IV seeded explicit IDs.

    Phase IV inserted fixed IDs, which do not advance the identity sequence.
    Without synchronizing, the next INSERT might attempt ID=1 and fail.
    Only moves the sequence forward; never lowers an existing sequence value.
    """
    assert table_name in ("director", "film")
    assert id_column in ("director_id", "film_id")
    qualified_name = SCHEMA + "." + table_name
    cur.execute("SELECT pg_get_serial_sequence(%s, %s)", (qualified_name, id_column))
    seq_name = cur.fetchone()[0]
    if not seq_name:
        raise RuntimeError(f"No identity sequence found for {qualified_name}.{id_column}")

    # PostgreSQL identity sequence names are known from pg_get_serial_sequence;
    # safely quote the returned name when interpolating an identifier.
    seq_parts = seq_name.split(".")
    cur.execute(sql.SQL("SELECT last_value, is_called FROM {}").format(
        sql.Identifier(*seq_parts)
    ))
    last_value, is_called = cur.fetchone()
    cur.execute(sql.SQL("SELECT COALESCE(MAX({}), 0) FROM {}").format(
        sql.Identifier(id_column), sql.Identifier(SCHEMA, table_name)
    ))
    max_id = cur.fetchone()[0]
    if max_id > last_value or (max_id == last_value and not is_called):
        cur.execute("SELECT setval(%s::regclass, %s, true)", (seq_name, max_id))


def add_director(first_name, last_name, birth_date=None, nationality=None):
    with db_connection() as conn, conn.cursor() as cur:
        # Serializes this bot's writes during the short sequence-sync step.
        cur.execute("LOCK TABLE film_festival.director IN SHARE ROW EXCLUSIVE MODE")
        _sync_identity(cur, "director", "director_id")
        cur.execute("""
            INSERT INTO film_festival.director
                (first_name, last_name, birth_date, nationality)
            VALUES (%s, %s, %s, %s)
            RETURNING director_id
        """, (first_name, last_name, birth_date, nationality))
        return cur.fetchone()[0]


def add_film(director_id, title, production_year, runtime_minutes,
             primary_genre, production_country, synopsis=None):
    with db_connection() as conn, conn.cursor() as cur:
        cur.execute("LOCK TABLE film_festival.film IN SHARE ROW EXCLUSIVE MODE")
        _sync_identity(cur, "film", "film_id")
        cur.execute("""
            INSERT INTO film_festival.film
                (director_id, title, production_year, runtime_minutes,
                 primary_genre, production_country, synopsis)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING film_id
        """, (director_id, title, production_year, runtime_minutes,
              primary_genre, production_country, synopsis))
        return cur.fetchone()[0]
