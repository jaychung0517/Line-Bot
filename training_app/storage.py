"""Separate local SQLite and persistent PostgreSQL backends for training records.

Both backends use the same portable SQL schema. Never fall back to local SQLite
when a configured PostgreSQL connection fails, because that could silently
lose decisions on a cloud restart.
"""
from pathlib import Path
import sqlite3

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS decisions (
        reviewer TEXT NOT NULL, dataset_sha TEXT NOT NULL, mode TEXT NOT NULL,
        chart_id TEXT NOT NULL, choice TEXT NOT NULL, success INTEGER NOT NULL,
        median_r REAL NOT NULL, answered_utc TEXT NOT NULL,
        PRIMARY KEY(reviewer, dataset_sha, mode, chart_id)
    )""",
    """CREATE TABLE IF NOT EXISTS practice_views (
        reviewer TEXT NOT NULL, dataset_sha TEXT NOT NULL, mode TEXT NOT NULL,
        chart_id TEXT NOT NULL, viewed_utc TEXT NOT NULL,
        PRIMARY KEY(reviewer, dataset_sha, mode, chart_id)
    )""",
    """CREATE TABLE IF NOT EXISTS training_rounds (
        reviewer TEXT NOT NULL, mode TEXT NOT NULL,
        round_no INTEGER NOT NULL, started_utc TEXT NOT NULL,
        pool_sha256 TEXT NOT NULL,
        PRIMARY KEY(reviewer, mode, round_no)
    )""",
    """CREATE TABLE IF NOT EXISTS training_round_items (
        reviewer TEXT NOT NULL, mode TEXT NOT NULL,
        round_no INTEGER NOT NULL, position INTEGER NOT NULL,
        dataset_sha TEXT NOT NULL, chart_id TEXT NOT NULL,
        viewed_utc TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(reviewer, mode, round_no, position),
        UNIQUE(reviewer, mode, round_no, dataset_sha, chart_id),
        FOREIGN KEY(reviewer, mode, round_no)
            REFERENCES training_rounds(reviewer, mode, round_no)
    )""",
    """CREATE INDEX IF NOT EXISTS training_rounds_items_lookup
       ON training_round_items(reviewer, mode, round_no)""",
    """CREATE TABLE IF NOT EXISTS training_favorites (
        reviewer TEXT NOT NULL, dataset_sha TEXT NOT NULL,
        chart_id TEXT NOT NULL, tags_json TEXT NOT NULL DEFAULT '[]',
        note TEXT NOT NULL DEFAULT '', marked_utc TEXT NOT NULL,
        PRIMARY KEY (reviewer, dataset_sha, chart_id)
    )""",
)


class RecordStore:
    """Context-managed DB handle compatible with sqlite3 and psycopg3."""

    def __init__(self, sqlite_path, database_url="", pool=None):
        self.sqlite_path = Path(sqlite_path)
        self.database_url = database_url or ""
        self.pool = pool
        self._pool_context = None
        self.conn = None

    def __enter__(self):
        if self.database_url:
            if not self.database_url.startswith(("postgresql://", "postgres://")):
                raise ValueError("TRAINER_DATABASE_URL 必須是 PostgreSQL 連線字串")
            # The pool is optional for tests or rollback; a pooled connection
            # preserves TLS handshakes across Streamlit fragment interactions.
            # Never expose a connection/session object to the browser.
            if self.pool is not None:
                self._pool_context = self.pool.connection()
                self.conn = self._pool_context.__enter__()
            else:
                import psycopg
                # SSL comes from the provider's private connection string.
                self.conn = psycopg.connect(self.database_url, connect_timeout=8)
        else:
            self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.sqlite_path, timeout=20)
        if self.database_url:
            # Production PostgreSQL migrations belong in the Supabase SQL Editor.
            # Repeating CREATE TABLE/INDEX DDL on every Streamlit rerun can fail
            # for a restricted connection role and incorrectly block READs.
            # Existing practice_views/decisions remain untouched.
            return self
        try:
            # Local SQLite may bootstrap its own disposable schema.
            for statement in SCHEMA:
                self.conn.execute(statement)
            self.conn.commit()
        except Exception:
            self.conn.close()
            self.conn = None
            raise
        return self

    def execute(self, statement, params=()):
        if self.conn is None:
            raise RuntimeError("RecordStore 已關閉")
        # sqlite3 uses ? positional parameters; psycopg3 uses %s.
        query = statement.replace("?", "%s") if self.database_url else statement
        return self.conn.execute(query, params)

    def __exit__(self, exc_type, exc, tb):
        try:
            if self._pool_context is not None:
                # psycopg_pool's context commits/rolls back and RETURNS the
                # connection to the pool; never close a borrowed connection.
                self._pool_context.__exit__(exc_type, exc, tb)
            elif self.conn is not None:
                try:
                    if exc_type is None:
                        self.conn.commit()
                    else:
                        self.conn.rollback()
                finally:
                    self.conn.close()
        finally:
            self._pool_context = None
            self.conn = None
        return False


def training_db_error_label(exc):
    """Describe the failure without echoing a DSN, SQL or user credentials.

    psycopg errors expose stable SQLSTATE codes, which are safer to surface
    than raw exception messages that could contain connection details.
    """
    sqlstate = getattr(exc, "sqlstate", None)
    if not sqlstate and getattr(exc, "__cause__", None):
        sqlstate = getattr(exc.__cause__, "sqlstate", None)
    if sqlstate in ("42P01", "42703"):
        return "輪次資料表尚未建立或欄位不完整（SQLSTATE 42P01/42703）。"
    if sqlstate == "42501":
        return "資料庫角色缺少輪次資料表的存取權（SQLSTATE 42501）。"
    if sqlstate and sqlstate.startswith("08"):
        return "PostgreSQL 連線失敗（SQLSTATE 08***）。"
    if sqlstate == "23505":
        return "輪次建立發生併發重複，請重新整理網頁（SQLSTATE 23505）。"
    if sqlstate:
        return f"PostgreSQL 輪次操作異常（SQLSTATE {sqlstate}）。"
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return "無法建立或維持 PostgreSQL 連線。"
    return "輪次存取失敗，詳細原因請查看私人 Streamlit App 的伺服器日誌。"
