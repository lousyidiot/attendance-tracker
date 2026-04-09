"""
SQLite3 database layer for the Attendance Tracker.

Schema
------
  staff          — employee master list
  panch_details  — biometric punch records
  shift_details  — shift configurations
  upload_log     — audit trail of every DB upload

Use load_excel_to_db.py (CLI) or the Upload Data page in app.py to populate the database.
"""

import os
import sqlite3
import json
import pandas as pd
from datetime import datetime
from pathlib import Path

# When running as a packaged .exe the launcher sets this env var to a
# writable, persistent location (%APPDATA%/AttendanceTracker/attendance.db).
# During normal development it falls back to the project directory.
_env_db = os.environ.get("ATTENDANCE_DB_PATH")
DB_PATH = Path(_env_db) if _env_db else Path(__file__).parent / "attendance.db"


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    """Create tables if they don't exist."""
    with get_connection(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS staff (
                emp_code    INTEGER,
                emp_name    TEXT,
                company     TEXT,
                department  TEXT,
                category    TEXT,
                shift_group TEXT,
                status      TEXT,
                emp_type    TEXT
            );

            CREATE TABLE IF NOT EXISTS panch_details (
                log_date     TEXT,
                device       TEXT,
                direction    TEXT,
                work_code    TEXT,
                emp_code     INTEGER,
                emp_name     TEXT,
                location     TEXT,
                status       TEXT,
                emp_type     TEXT,
                att_state    TEXT,
                verify_mode  TEXT,
                entry_status TEXT,
                photo        TEXT
            );

            CREATE TABLE IF NOT EXISTS shift_details (
                shift_id   TEXT,
                shift_name TEXT
            );

            CREATE TABLE IF NOT EXISTS upload_log (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                uploaded_by  TEXT    NOT NULL,
                data_month   TEXT    NOT NULL,
                mode         TEXT    NOT NULL,
                files        TEXT,
                rows_staff   INTEGER,
                rows_panch   INTEGER,
                rows_shift   INTEGER,
                uploaded_at  TEXT    NOT NULL
            );
        """)


# ── Loaders ──────────────────────────────────────────────────────────────────

def load_staff(db_path: Path = DB_PATH) -> pd.DataFrame:
    with get_connection(db_path) as conn:
        df = pd.read_sql_query("SELECT * FROM staff", conn)
    df.columns = ['Emp Code', 'Emp Name', 'Company', 'Department',
                  'Category', 'Shift Group', 'Status', 'Emp Type']
    df['Emp Code'] = pd.to_numeric(df['Emp Code'], errors='coerce')
    return df.dropna(subset=['Emp Code'])


def load_panch(db_path: Path = DB_PATH) -> pd.DataFrame:
    with get_connection(db_path) as conn:
        df = pd.read_sql_query("SELECT * FROM panch_details", conn)
    df.columns = ['Log Date', 'Device', 'Direction', 'WorkCode', 'Emp Code', 'Emp Name',
                  'Location', 'Status', 'Emp Type', 'AttState', 'Verify Mode',
                  'Entry Status', 'Photo']
    df['Log Date'] = pd.to_datetime(df['Log Date'], errors='coerce')
    df['Emp Code'] = pd.to_numeric(df['Emp Code'], errors='coerce')
    df = df.dropna(subset=['Log Date', 'Emp Code'])

    # Some biometric exports put "Check-Out" in AttState for every row
    # while the Direction column correctly has "in" / "out".
    # Normalise: wherever Direction is in/out, derive AttState from it.
    _dir_map = {'in': 'Check-In', 'out': 'Check-Out'}
    derived = df['Direction'].str.strip().str.lower().map(_dir_map)
    mask = derived.notna()
    df.loc[mask, 'AttState'] = derived[mask]

    df['Date'] = df['Log Date'].dt.date
    df['Time'] = df['Log Date'].dt.time
    df['Hour'] = df['Log Date'].dt.hour
    return df


def load_shifts(db_path: Path = DB_PATH) -> pd.DataFrame:
    with get_connection(db_path) as conn:
        df = pd.read_sql_query("SELECT * FROM shift_details", conn)
    if df.empty:
        return df
    df.columns = ['Shift ID', 'Shift Name']
    return df


def table_counts(db_path: Path = DB_PATH) -> dict:
    """Return row counts for each table — used by the UI to check data readiness."""
    with get_connection(db_path) as conn:
        counts = {}
        for table in ('staff', 'panch_details', 'shift_details'):
            row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            counts[table] = row[0]
    return counts


# ── Upload log ────────────────────────────────────────────────────────────────

def log_upload(
    uploaded_by: str,
    data_month: str,
    mode: str,
    files: list[str],
    rows_staff: int | None,
    rows_panch: int | None,
    rows_shift: int | None,
    db_path: Path = DB_PATH,
) -> None:
    """Insert one row into upload_log."""
    with get_connection(db_path) as conn:
        conn.execute(
            """INSERT INTO upload_log
               (uploaded_by, data_month, mode, files, rows_staff, rows_panch, rows_shift, uploaded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                uploaded_by,
                data_month,
                mode,
                json.dumps(files),
                rows_staff,
                rows_panch,
                rows_shift,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )


def get_upload_log(db_path: Path = DB_PATH) -> pd.DataFrame:
    """Return the full upload_log as a DataFrame, newest first."""
    with get_connection(db_path) as conn:
        df = pd.read_sql_query(
            "SELECT * FROM upload_log ORDER BY id DESC", conn
        )
    if df.empty:
        return df
    df['files'] = df['files'].apply(lambda v: ", ".join(json.loads(v)) if v else "")
    df.columns = ['ID', 'Uploaded By', 'Data Month', 'Mode', 'Files',
                  'Rows Staff', 'Rows Panch', 'Rows Shift', 'Uploaded At']
    return df
