# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the Streamlit web app
streamlit run app.py

# Run the Flet desktop app
python main.py

# Build distributable desktop app (must be run on target OS)
python build.py
# → Mac:     dist/AttendanceDashboard.app
# → Windows: dist/AttendanceDashboard/AttendanceDashboard.exe
```

## Architecture

There are **two separate UI implementations** that share the same `core.py` logic layer:

| File | Role |
|------|------|
| `core.py` | Pure data/logic layer — no GUI, no side effects |
| `app.py` | Streamlit web app (browser-based) |
| `main.py` | Flet desktop app (uses `flet` library) |
| `attendance.spec` | PyInstaller spec for building `main.py` into a native app |

> **Note:** The README and `attendance.spec` reference PyQt6, but `main.py` currently uses Flet. The spec's `hiddenimports` are outdated and may need updating if the build is used.

### core.py — Data Pipeline

All data logic lives here as pure functions operating on pandas DataFrames:

1. **`parse_staff()`** — reads `staff.xlsx`; expects rows starting at row 2 (skips header row 1); maps to fixed columns: `Emp Code`, `Emp Name`, `Company`, `Department`, `Category`, `Shift Group`, `Status`, `Emp Type`.
2. **`parse_panch()`** — reads `Panch_Details.xlsx`; expects `Log Date` and `Emp Code` columns, `AttState` values of `"Check-In"` / `"Check-Out"`.
3. **`compute_daily_hours()`** — pairs Check-In/Check-Out events per employee; credits hours to the **Check-In date** (night-shift safe). Unpaired Check-Ins are discarded.
4. **`compute_attendance()`** — joins daily hours to staff master; statuses: `Present`, `Absent`, `Partial (No Check-Out)`.
5. **`build_date_range_attendance()`** — loops `compute_attendance()` over a date range.
6. **`export_to_excel()`** — writes a multi-sheet `.xlsx` report using openpyxl.

### Input Excel Format

- `staff.xlsx`: Two header rows; data starts at row 3; 8 columns in fixed order (see `parse_staff`).
- `Panch_Details.xlsx`: Single header row; must contain `Log Date`, `Emp Code`, `AttState` columns.
- `Shift_Details.xlsx`: Currently unused in core logic; uploaded in the UI but not parsed.
