"""
tests/test_db.py
─────────────────
Tests for db.py — schema creation, upload log, and data loaders.
Uses an in-memory SQLite database for each test so nothing touches disk.

Run with:
    pytest tests/test_db.py -v
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import json
import sqlite3
import pytest
import pandas as pd
from pathlib import Path
from datetime import datetime

import db


# ── Fixture: isolated in-memory DB path ──────────────────────────────────────
# SQLite supports the special URI "file::memory:?cache=shared" but the simplest
# approach for isolation is to use a temp file per test.

@pytest.fixture
def tmp_db(tmp_path):
    """Return a Path to a fresh, initialised temporary database."""
    path = tmp_path / "test.db"
    db.init_db(path)
    return path


# ══════════════════════════════════════════════════════════════════════════════
# init_db — schema creation
# ══════════════════════════════════════════════════════════════════════════════

class TestInitDb:

    def test_creates_all_four_tables(self, tmp_db):
        conn = sqlite3.connect(tmp_db)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        conn.close()
        assert {"staff", "panch_details", "shift_details", "upload_log"} <= tables

    def test_idempotent_second_call_does_not_crash(self, tmp_db):
        """Calling init_db twice on the same file must not raise."""
        db.init_db(tmp_db)  # second call

    def test_upload_log_has_expected_columns(self, tmp_db):
        conn = sqlite3.connect(tmp_db)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(upload_log)").fetchall()}
        conn.close()
        expected = {"id", "uploaded_by", "data_month", "mode",
                    "files", "rows_staff", "rows_panch", "rows_shift", "uploaded_at"}
        assert expected == cols


# ══════════════════════════════════════════════════════════════════════════════
# log_upload / get_upload_log
# ══════════════════════════════════════════════════════════════════════════════

class TestUploadLog:

    def test_log_and_retrieve_one_entry(self, tmp_db):
        db.log_upload(
            uploaded_by="Rahul",
            data_month="2026-04",
            mode="append",
            files=["Panch_Details.xlsx"],
            rows_staff=None,
            rows_panch=100,
            rows_shift=None,
            db_path=tmp_db,
        )
        log = db.get_upload_log(tmp_db)
        assert len(log) == 1
        row = log.iloc[0]
        assert row["Uploaded By"] == "Rahul"
        assert row["Data Month"] == "2026-04"
        assert row["Mode"] == "append"
        assert "Panch_Details.xlsx" in row["Files"]
        assert row["Rows Panch"] == 100

    def test_multiple_entries_newest_first(self, tmp_db):
        for i in range(3):
            db.log_upload("User", f"2026-0{i+1}", "append",
                          ["f.xlsx"], 10, 50, 5, db_path=tmp_db)
        log = db.get_upload_log(tmp_db)
        assert len(log) == 3
        # Newest first: ID descending
        assert log.iloc[0]["ID"] > log.iloc[1]["ID"]

    def test_empty_log_returns_empty_dataframe(self, tmp_db):
        log = db.get_upload_log(tmp_db)
        assert log.empty

    def test_files_stored_as_comma_separated(self, tmp_db):
        db.log_upload("User", "2026-04", "append",
                      ["staff.xlsx", "Panch_Details.xlsx"], 10, 50, None,
                      db_path=tmp_db)
        log = db.get_upload_log(tmp_db)
        assert "staff.xlsx" in log.iloc[0]["Files"]
        assert "Panch_Details.xlsx" in log.iloc[0]["Files"]

    def test_uploaded_at_is_valid_datetime(self, tmp_db):
        db.log_upload("User", "2026-04", "append", [], None, None, None, db_path=tmp_db)
        log = db.get_upload_log(tmp_db)
        ts_str = log.iloc[0]["Uploaded At"]
        # Must parse without error
        datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")


# ══════════════════════════════════════════════════════════════════════════════
# table_counts
# ══════════════════════════════════════════════════════════════════════════════

class TestTableCounts:

    def test_empty_tables_return_zero(self, tmp_db):
        counts = db.table_counts(tmp_db)
        assert counts == {"staff": 0, "panch_details": 0, "shift_details": 0}

    def test_counts_after_insert(self, tmp_db):
        conn = sqlite3.connect(tmp_db)
        conn.execute("INSERT INTO staff VALUES (1,'Alice','H','IT','FTE','GEN','Active','Permanent')")
        conn.execute("INSERT INTO staff VALUES (2,'Bob','H','HR','FTE','GEN','Active','Permanent')")
        conn.commit()
        conn.close()
        counts = db.table_counts(tmp_db)
        assert counts["staff"] == 2
        assert counts["panch_details"] == 0


# ══════════════════════════════════════════════════════════════════════════════
# load_staff
# ══════════════════════════════════════════════════════════════════════════════

class TestLoadStaff:

    def _insert_staff(self, tmp_db, rows):
        conn = sqlite3.connect(tmp_db)
        conn.executemany(
            "INSERT INTO staff VALUES (?,?,?,?,?,?,?,?)", rows
        )
        conn.commit()
        conn.close()

    def test_returns_correct_columns(self, tmp_db):
        result = db.load_staff(tmp_db)
        assert list(result.columns) == [
            "Emp Code", "Emp Name", "Company", "Department",
            "Category", "Shift Group", "Status", "Emp Type"
        ]

    def test_loads_inserted_rows(self, tmp_db):
        self._insert_staff(tmp_db, [
            (1, "Alice", "H", "Nurse",   "FTE", "NUR", "Active", "Permanent"),
            (2, "Bob",   "H", "Lab",     "FTE", "LAB", "Active", "Permanent"),
        ])
        result = db.load_staff(tmp_db)
        assert len(result) == 2
        assert set(result["Emp Code"].tolist()) == {1, 2}

    def test_drops_null_emp_code(self, tmp_db):
        self._insert_staff(tmp_db, [
            (1,    "Alice", "H", "Nurse", "FTE", "NUR", "Active", "Permanent"),
            (None, "Ghost", "H", "Nurse", "FTE", "NUR", "Active", "Permanent"),
        ])
        result = db.load_staff(tmp_db)
        assert len(result) == 1
        assert result.iloc[0]["Emp Name"] == "Alice"

    def test_empty_table_returns_empty_df(self, tmp_db):
        result = db.load_staff(tmp_db)
        assert result.empty


# ══════════════════════════════════════════════════════════════════════════════
# load_panch — including AttState normalisation from Direction
# ══════════════════════════════════════════════════════════════════════════════

class TestLoadPanch:

    def _insert_panch(self, tmp_db, rows):
        """rows: list of (log_date, device, direction, work_code, emp_code,
                          emp_name, location, status, emp_type, att_state,
                          verify_mode, entry_status, photo)"""
        conn = sqlite3.connect(tmp_db)
        conn.executemany(
            "INSERT INTO panch_details VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows
        )
        conn.commit()
        conn.close()

    def _row(self, ts, direction, att_state, emp_code=1):
        return (ts, "DEV1", direction, "0", emp_code,
                "Alice", None, "Working", "Permanent",
                att_state, "VS_FP", "Approved", None)

    def test_basic_load(self, tmp_db):
        self._insert_panch(tmp_db, [
            self._row("2026-04-01 07:00:00", "in",  "Check-In"),
            self._row("2026-04-01 13:00:00", "out", "Check-Out"),
        ])
        result = db.load_panch(tmp_db)
        assert len(result) == 2
        assert "Date" in result.columns
        assert "Hour" in result.columns

    def test_att_state_normalised_from_direction(self, tmp_db):
        """Biometric bug: AttState='Check-Out' for all rows.
        Direction='in' should override to 'Check-In'."""
        self._insert_panch(tmp_db, [
            self._row("2026-04-01 09:56:00", "in",  "Check-Out"),  # bug: att_state wrong
            self._row("2026-04-01 13:56:00", "out", "Check-Out"),  # correct
            self._row("2026-04-01 14:56:00", "in",  "Check-Out"),  # bug
            self._row("2026-04-01 21:56:00", "out", "Check-Out"),  # correct
        ])
        result = db.load_panch(tmp_db)
        att_states = result["AttState"].tolist()
        assert att_states == ["Check-In", "Check-Out", "Check-In", "Check-Out"]

    def test_date_column_derived_correctly(self, tmp_db):
        self._insert_panch(tmp_db, [
            self._row("2026-04-01 18:50:00", "in", "Check-In"),
        ])
        result = db.load_panch(tmp_db)
        from datetime import date
        assert result.iloc[0]["Date"] == date(2026, 4, 1)

    def test_drops_invalid_dates(self, tmp_db):
        self._insert_panch(tmp_db, [
            self._row("2026-04-01 07:00:00", "in",  "Check-In"),
            self._row("not-a-date",           "out", "Check-Out"),
        ])
        result = db.load_panch(tmp_db)
        assert len(result) == 1

    def test_empty_table_returns_empty_df(self, tmp_db):
        result = db.load_panch(tmp_db)
        assert result.empty


# ══════════════════════════════════════════════════════════════════════════════
# load_shifts
# ══════════════════════════════════════════════════════════════════════════════

class TestLoadShifts:

    def test_returns_shift_id_and_name(self, tmp_db):
        conn = sqlite3.connect(tmp_db)
        conn.execute("INSERT INTO shift_details VALUES ('NUR','Nurse Shift')")
        conn.commit()
        conn.close()
        result = db.load_shifts(tmp_db)
        assert list(result.columns) == ["Shift ID", "Shift Name"]
        assert result.iloc[0]["Shift ID"] == "NUR"

    def test_empty_returns_empty_df(self, tmp_db):
        result = db.load_shifts(tmp_db)
        assert result.empty
