#!/usr/bin/env python3
"""
load_excel_to_db.py — Import Excel files into the attendance SQLite database.

Usage
-----
    # Load all three files at once
    python load_excel_to_db.py --staff staff.xlsx --panch Panch_Details.xlsx --shift Shift_Details.xlsx

    # Load only one file (e.g. after a new punch export)
    python load_excel_to_db.py --panch Panch_Details.xlsx

    # Replace existing data instead of appending
    python load_excel_to_db.py --panch Panch_Details.xlsx --replace

    # Point to a different database file
    python load_excel_to_db.py --staff staff.xlsx --db /path/to/other.db
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

import db as database


# ── Excel parsers ─────────────────────────────────────────────────────────────

def _read_staff(path: Path) -> pd.DataFrame:
    """
    staff.xlsx has two header rows; data starts at row 3.
    We skip row 0 (header row 1) and use row 1 as our own header,
    then rename to the canonical 8-column schema.
    """
    df = pd.read_excel(path, header=0, skiprows=1)
    df = df.iloc[:, :8].copy()
    df.columns = ['emp_code', 'emp_name', 'company', 'department',
                  'category', 'shift_group', 'status', 'emp_type']
    df['emp_code'] = pd.to_numeric(df['emp_code'], errors='coerce')
    return df.dropna(subset=['emp_code'])


def _read_panch(path: Path) -> pd.DataFrame:
    """
    Panch_Details.xlsx has a single header row.
    Expects columns: Log Date, Device, Direction, WorkCode, Emp Code,
                     Emp Name, Location, Status, Emp Type, AttState,
                     Verify Mode, Entry Status, Photo
    """
    df = pd.read_excel(path, header=0, skiprows=1)
    df = df.iloc[:, :13].copy()
    df.columns = ['log_date', 'device', 'direction', 'work_code', 'emp_code',
                  'emp_name', 'location', 'status', 'emp_type', 'att_state',
                  'verify_mode', 'entry_status', 'photo']
    df['log_date'] = pd.to_datetime(df['log_date'], errors='coerce').dt.strftime('%Y-%m-%d %H:%M:%S')
    df['emp_code'] = pd.to_numeric(df['emp_code'], errors='coerce')
    return df.dropna(subset=['log_date', 'emp_code'])


def _read_shifts(path: Path) -> pd.DataFrame:
    """
    Shift_Details.xlsx — two columns: Shift ID, Shift Name.
    """
    df = pd.read_excel(path, header=0, skiprows=1)
    df = df.dropna(how='all').iloc[:, :2].copy()
    df.columns = ['shift_id', 'shift_name']
    return df


# ── Loader helpers ────────────────────────────────────────────────────────────

def _load(df: pd.DataFrame, table: str, replace: bool, db_path: Path) -> int:
    if_exists = 'replace' if replace else 'append'
    import sqlite3
    conn = sqlite3.connect(db_path)
    try:
        df.to_sql(table, conn, if_exists=if_exists, index=False)
        conn.commit()
    finally:
        conn.close()
    return len(df)


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import attendance Excel files into SQLite."
    )
    parser.add_argument('--staff',   type=Path, help='Path to staff.xlsx')
    parser.add_argument('--panch',   type=Path, help='Path to Panch_Details.xlsx')
    parser.add_argument('--shift',   type=Path, help='Path to Shift_Details.xlsx')
    parser.add_argument('--replace', action='store_true',
                        help='Replace table contents instead of appending')
    parser.add_argument('--db',      type=Path, default=database.DB_PATH,
                        help=f'Path to SQLite database (default: {database.DB_PATH})')
    args = parser.parse_args()

    if not any([args.staff, args.panch, args.shift]):
        parser.print_help()
        sys.exit(1)

    # Ensure schema exists
    database.init_db(args.db)
    print(f"Database: {args.db}")

    if args.staff:
        if not args.staff.exists():
            print(f"[ERROR] File not found: {args.staff}", file=sys.stderr)
            sys.exit(1)
        df = _read_staff(args.staff)
        n = _load(df, 'staff', args.replace, args.db)
        print(f"  staff         → {n} rows {'replaced' if args.replace else 'appended'}")

    if args.panch:
        if not args.panch.exists():
            print(f"[ERROR] File not found: {args.panch}", file=sys.stderr)
            sys.exit(1)
        df = _read_panch(args.panch)
        n = _load(df, 'panch_details', args.replace, args.db)
        print(f"  panch_details → {n} rows {'replaced' if args.replace else 'appended'}")

    if args.shift:
        if not args.shift.exists():
            print(f"[ERROR] File not found: {args.shift}", file=sys.stderr)
            sys.exit(1)
        df = _read_shifts(args.shift)
        n = _load(df, 'shift_details', args.replace, args.db)
        print(f"  shift_details → {n} rows {'replaced' if args.replace else 'appended'}")

    print("Done.")


if __name__ == '__main__':
    main()
