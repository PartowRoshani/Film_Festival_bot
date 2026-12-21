from pathlib import Path
import psycopg2
import database

SCRIPT = Path(__file__).resolve().parent / "sql" / "optional_create_tables.sql"

if __name__ == "__main__":
    try:
        with database.db_connection() as conn, conn.cursor() as cursor:
            cursor.execute(SCRIPT.read_text(encoding="utf-8"))
        print("SUCCESS: film_festival.director and film_festival.film are ready.")
        print("No existing rows were deleted. You can now add rows using the bot.")
    except psycopg2.Error as exc:
        print("Database setup failed:", str(exc))
        raise SystemExit(1)
