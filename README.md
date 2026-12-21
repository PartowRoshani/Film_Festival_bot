# Film Festival Telegram Bot

**Database Assignment 2 — Film Festival Management System**

A Telegram bot built with **Python**, **pyTelegramBotAPI**, and **PostgreSQL**. It adapts the instructor's library-management bot example to a film festival database. Users can sign in as an administrator, add directors and films, view records, and run SQL queries across two related tables directly from Telegram.

## Database design

The assignment uses two tables from the Film Festival Management System:

| Table | Primary key | Relevant fields |
| --- | --- | --- |
| `film_festival.director` | `director_id` | `first_name`, `last_name`, `birth_date`, `nationality` |
| `film_festival.film` | `film_id` | `director_id` (foreign key), `title`, `production_year`, `runtime_minutes`, `primary_genre`, `production_country`, `synopsis` |

**Relationship:** `director (1) ─── (N) film`. One director can have many films; each film references one director through `film.director_id`.

The bot demonstrates `INSERT`, `SELECT`, `INNER JOIN`, `LEFT JOIN`, `WHERE`, `ILIKE`, `GROUP BY`, and `COUNT` using parameterized SQL queries.

## Features

- Administrator login and logout using credentials stored in environment variables.
- Add a director and save the record to PostgreSQL.
- Add a film linked to an existing director by `director_id`.
- List directors and films, including each film's director name.
- Search for films by title or director name.
- Display films belonging to a particular director.
- Show the number of films per director, including directors without films.
- Cancel input flows with `/cancel`.

The bot is designed for private Telegram chats. An optional Telegram user ID allowlist is supported.

## Project structure

```text
Film-Festival-Telegram-Bot/
├── bot.py                     # Telegram handlers and menus
├── database.py                # PostgreSQL connection and queries
├── setup_tables.py            # Optional setup for an empty database
├── check_connection.py        # Test database connectivity
├── requirements.txt           # Python dependencies
├── .env.example               # Safe configuration template
├── .gitignore                 # Excludes secrets and local files
├── sql/
│   ├── optional_create_tables.sql
│   └── demo_queries.sql
├── tests/
│   ├── test_bot_flow.py
│   └── test_contract.py
└── README.md
```

## Requirements

- Python 3.10 or later
- A PostgreSQL database (for example, **Neon** or local PostgreSQL)
- A Telegram bot token created with [@BotFather](https://t.me/BotFather)
- Internet access to both the PostgreSQL server and `api.telegram.org`

## Installation and setup

The following commands are for **Windows PowerShell**. Run them from the project directory.

**1. Create a virtual environment and install dependencies:**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2. Create your private environment file:**

```powershell
Copy-Item .env.example .env
notepad .env
```

For the instructor-style **Neon** configuration, enter your own values:

```dotenv
BOT_TOKEN=YOUR_NEW_TELEGRAM_BOT_TOKEN
DB_URI=YOUR_POSTGRESQL_CONNECTION_STRING
ADMIN_USERNAME=YOUR_ADMIN_USERNAME
ADMIN_PASSWORD=YOUR_STRONG_ADMIN_PASSWORD
# Optional: ALLOWED_TELEGRAM_USER_ID=YOUR_NUMERIC_TELEGRAM_USER_ID
```

`DB_URI` takes precedence over the separate `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, and `PGPASSWORD` settings. To use a local PostgreSQL database instead, leave `DB_URI` unset and fill in the `PG*` values in `.env`.

> **Security:** Never upload `.env`, a real bot token, or a database password to GitHub. Commit only `.env.example` with placeholders. Rotate credentials if they have been exposed.

**3. Prepare the database (only for an empty database):**

```powershell
.\.venv\Scripts\python.exe setup_tables.py
```

This creates the `film_festival` schema and the `director` and `film` tables if they do not already exist. It does **not** remove existing records. If these tables are already present in your Phase IV database, skip this step.

**4. Check the database connection:**

```powershell
.\.venv\Scripts\python.exe check_connection.py
```

**5. Start the Telegram bot:**

```powershell
.\.venv\Scripts\python.exe bot.py
```

Open your bot in Telegram, send `/start`, and log in using `ADMIN_USERNAME` and `ADMIN_PASSWORD`. Keep the terminal running while using the bot. Press **Ctrl+C** to stop it.

## Telegram commands

| Command | Description |
| --- | --- |
| `/start` | Start the bot and show the login screen |
| `/help` | Show the welcome/login screen |
| `/menu` | Open the main menu after login |
| `/id` | Show your Telegram user ID for optional access restrictions |
| `/cancel` | Cancel the current input operation |
| `/logout` | Log out of the bot |

The main menu also provides Persian buttons to add, list, search, and report on films and directors.

## SQL relationship example

```sql
SELECT
    f.film_id,
    f.title,
    d.first_name || ' ' || d.last_name AS director_name
FROM film_festival.film AS f
JOIN film_festival.director AS d
    ON f.director_id = d.director_id
ORDER BY f.film_id;
```

Additional read-only examples are provided in [`sql/demo_queries.sql`](sql/demo_queries.sql).

## Suggested assignment demonstration

1. Start the bot and sign in as the administrator.
2. Add a new director using the **Add Director** button.
3. Add a film using the returned `director_id`.
4. Display the film list and verify that the film is shown with its director's name.
5. Search for the film and view the film-count report.
6. Optionally run the example `JOIN` query in pgAdmin to verify the inserted records.

These steps demonstrate **data insertion through Telegram** and **SQL queries over related PostgreSQL tables**, as required by the assignment.

## Notes

- This repository covers **two related tables**, not the entire eight-table film festival database.
- A separate Neon database does not automatically contain the local project's sample records; new records can be entered through the bot.
- The bot uses long polling, so the Python process must remain active.
- Database access uses parameterized SQL through `psycopg2`; it does not use an ORM.

**Reference implementation:** [Instructor's library-management Telegram bot](https://github.com/milad-ai/test_cs_bot).
