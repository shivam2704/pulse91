"""
pulse91/core/services/migrations.py
Automatic, idempotent PostgreSQL / Supabase SQL migration runner on FastAPI startup.
Tracks applied files in `public.schema_migrations`.
"""

import os
import logging
from pathlib import Path

logger = logging.getLogger("pulse91.migrations")

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "supabase" / "migrations"


def run_migrations() -> None:
    """
    Applies any pending *.sql files in supabase/migrations/ when DATABASE_URL is configured.
    Safe no-op when DATABASE_URL is unset or psycopg is unavailable.
    """
    db_url = (os.getenv("DATABASE_URL") or os.getenv("SUPABASE_DB_URL") or "").strip()
    if not db_url:
        logger.info("DATABASE_URL not set; skipping automatic SQL migrations.")
        return

    if not MIGRATIONS_DIR.exists():
        return

    try:
        import psycopg
    except ImportError:
        logger.warning("psycopg not installed; skipping automatic SQL migrations.")
        return

    sql_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not sql_files:
        return

    try:
        with psycopg.connect(db_url, connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_try_advisory_xact_lock(91009100)")
                locked = cur.fetchone()
                if not locked or not locked[0]:
                    logger.info("Another instance holds migration advisory lock; skipping.")
                    return
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS public.schema_migrations (
                        version TEXT PRIMARY KEY,
                        applied_at TIMESTAMPTZ DEFAULT NOW()
                    );
                    """
                )
                conn.commit()

                cur.execute("SELECT version FROM public.schema_migrations;")
                applied = {row[0] for row in cur.fetchall()}

                # Baseline 001_initial_schema.sql if DB already has core tables from manual setup
                if not applied:
                    cur.execute("SELECT to_regclass('public.portfolio') IS NOT NULL;")
                    has_portfolio = bool(cur.fetchone()[0])
                    if has_portfolio and sql_files[0].name.startswith("001_"):
                        cur.execute(
                            "INSERT INTO public.schema_migrations (version) VALUES (%s) ON CONFLICT DO NOTHING;",
                            (sql_files[0].name,),
                        )
                        conn.commit()
                        applied.add(sql_files[0].name)
                        logger.info(f"Baselined existing schema migration: {sql_files[0].name}")

                for sql_path in sql_files:
                    if sql_path.name in applied:
                        continue
                    sql_text = sql_path.read_text(encoding="utf-8").strip()
                    if not sql_text:
                        continue
                    logger.info(f"Applying migration: {sql_path.name}")
                    cur.execute(sql_text)
                    cur.execute(
                        "INSERT INTO public.schema_migrations (version) VALUES (%s);",
                        (sql_path.name,),
                    )
                    conn.commit()
                    logger.info(f"Applied migration: {sql_path.name}")
    except Exception as e:
        logger.error(f"Database migration error: {e}")
