"""Test the Phase IV PostgreSQL connection without a Telegram token."""
import psycopg2
import database

if __name__ == "__main__":
    try:
        info = database.check_schema()
        counts = database.get_counts()
        print("Connection successful!")
        print("Database:", info["database_name"])
        print("User:", info["db_user"])
        print("Schema: film_festival")
        print("Directors:", counts["director_count"])
        print("Films:", counts["film_count"])
        print("SUCCESS: Both linked Phase IV tables are available.")
    except (psycopg2.Error, RuntimeError) as exc:
        print("Connection check failed:", str(exc))
        raise SystemExit(1)
