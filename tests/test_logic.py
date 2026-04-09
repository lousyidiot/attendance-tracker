"""
tests/test_logic.py
────────────────────
Tests for the pure logic functions defined in app.py:

  _robust_parse_dates      — tolerant date parsing (handles 24-hr + AM/PM)
  compute_daily_hours      — CI/CO pairing; one record per session
  detect_shift             — ±60-min buffer window matching
  expected_hours           — scheduled duration from SHIFT_CONFIG
  compute_attendance       — join daily hours with staff master
  day_level_status         — collapse per-session rows to one per (emp, date)

Run with:
    pytest tests/test_logic.py -v
"""

import pytest
import pandas as pd
from datetime import date, datetime


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_staff(records=None):
    if records is None:
        records = [
            {"Emp Code": 1, "Emp Name": "Alice", "Company": "H",
             "Department": "Nurse",  "Category": "FTE", "Shift Group": "NUR",
             "Status": "Active", "Emp Type": "Permanent"},
            {"Emp Code": 2, "Emp Name": "Bob",   "Company": "H",
             "Department": "Lab",    "Category": "FTE", "Shift Group": "LAB",
             "Status": "Active", "Emp Type": "Permanent"},
        ]
    return pd.DataFrame(records)


def make_panch(events):
    """events: list of (emp_code, timestamp_str, att_state)"""
    rows = []
    for emp, ts_str, state in events:
        ts = pd.Timestamp(ts_str)
        rows.append({
            "Emp Code": int(emp),
            "Log Date": ts,
            "AttState": state,
            "Date": ts.date(),
        })
    return pd.DataFrame(rows)


# ══════════════════════════════════════════════════════════════════════════════
# _robust_parse_dates
# ══════════════════════════════════════════════════════════════════════════════

class TestRobustParseDates:

    def test_standard_datetime_string(self, app):
        s = pd.Series(["2026-04-01 18:50:00"])
        result = app._robust_parse_dates(s)
        assert result.iloc[0] == pd.Timestamp("2026-04-01 18:50:00")

    def test_24hr_with_am_suffix(self, app):
        """'14:56:00 AM' — invalid AM/PM on 24-hr time — must still parse."""
        s = pd.Series(["04/04/2026 14:56:00 AM"])
        result = app._robust_parse_dates(s)
        assert result.iloc[0] == pd.Timestamp("2026-04-04 14:56:00")

    def test_24hr_with_pm_suffix(self, app):
        """'21:56:00 AM' — hours > 12 with AM marker."""
        s = pd.Series(["04/04/2026 21:56:00 AM"])
        result = app._robust_parse_dates(s)
        assert result.iloc[0] == pd.Timestamp("2026-04-04 21:56:00")

    def test_mixed_formats_in_same_column(self, app):
        """Rows 1-2 are datetime cells; rows 3-4 are text with bad AM/PM."""
        s = pd.Series([
            pd.Timestamp("2026-04-04 09:56:00"),   # already datetime
            pd.Timestamp("2026-04-04 13:56:00"),
            "04/04/2026 14:56:00 AM",               # text with bad suffix
            "04/04/2026 21:56:00 AM",
        ])
        result = app._robust_parse_dates(s)
        assert result.notna().all()
        assert result.iloc[2] == pd.Timestamp("2026-04-04 14:56:00")
        assert result.iloc[3] == pd.Timestamp("2026-04-04 21:56:00")

    def test_nat_for_truly_unparseable(self, app):
        s = pd.Series(["not-a-date"])
        result = app._robust_parse_dates(s)
        assert pd.isna(result.iloc[0])

    def test_none_values_stay_nat(self, app):
        s = pd.Series([None, "2026-04-01 08:00:00"])
        result = app._robust_parse_dates(s)
        assert pd.isna(result.iloc[0])
        assert result.iloc[1] == pd.Timestamp("2026-04-01 08:00:00")


# ══════════════════════════════════════════════════════════════════════════════
# compute_daily_hours
# ══════════════════════════════════════════════════════════════════════════════

class TestComputeDailyHours:

    def test_basic_8_hour_day(self, app):
        panch = make_panch([
            (1, "2026-04-01 08:00", "Check-In"),
            (1, "2026-04-01 16:00", "Check-Out"),
        ])
        result = app.compute_daily_hours(panch)
        assert len(result) == 1
        assert result.iloc[0]["Hours Worked"] == pytest.approx(8.0)
        assert result.iloc[0]["Date"] == date(2026, 4, 1)

    def test_night_shift_credits_to_checkin_date(self, app):
        """CI 01-Apr 18:50 → CO 02-Apr 07:00: record on 01-Apr."""
        panch = make_panch([
            (1, "2026-04-01 18:50", "Check-In"),
            (1, "2026-04-02 07:00", "Check-Out"),
        ])
        result = app.compute_daily_hours(panch)
        assert len(result) == 1
        assert result.iloc[0]["Date"] == date(2026, 4, 1)
        assert result.iloc[0]["Hours Worked"] == pytest.approx(12.17, abs=0.01)

    def test_two_sessions_same_day_two_records(self, app):
        """Morning + evening shift on same day → two separate rows."""
        panch = make_panch([
            (1, "2026-04-04 09:56", "Check-In"),
            (1, "2026-04-04 13:56", "Check-Out"),
            (1, "2026-04-04 14:56", "Check-In"),
            (1, "2026-04-04 21:56", "Check-Out"),
        ])
        result = app.compute_daily_hours(panch)
        assert len(result) == 2
        assert all(r["Date"] == date(2026, 4, 4) for _, r in result.iterrows())
        hours = sorted(result["Hours Worked"].tolist())
        assert hours[0] == pytest.approx(4.0)
        assert hours[1] == pytest.approx(7.0)

    def test_unpaired_checkin_becomes_partial(self, app):
        panch = make_panch([
            (1, "2026-04-01 08:00", "Check-In"),
        ])
        result = app.compute_daily_hours(panch)
        assert len(result) == 1
        assert result.iloc[0]["_partial"] is True
        assert pd.isna(result.iloc[0]["Check Out"])

    def test_checkout_without_checkin_ignored(self, app):
        panch = make_panch([
            (1, "2026-04-01 07:00", "Check-Out"),  # no prior CI
            (1, "2026-04-01 09:00", "Check-In"),
            (1, "2026-04-01 17:00", "Check-Out"),
        ])
        result = app.compute_daily_hours(panch)
        assert len(result) == 1
        assert result.iloc[0]["Hours Worked"] == pytest.approx(8.0)

    def test_multiple_employees_independent(self, app):
        panch = make_panch([
            (1, "2026-04-01 09:00", "Check-In"),
            (1, "2026-04-01 17:00", "Check-Out"),
            (2, "2026-04-01 10:00", "Check-In"),
            (2, "2026-04-01 14:00", "Check-Out"),
        ])
        result = app.compute_daily_hours(panch)
        assert len(result) == 2
        r1 = result[result["Emp Code"] == 1].iloc[0]
        r2 = result[result["Emp Code"] == 2].iloc[0]
        assert r1["Hours Worked"] == pytest.approx(8.0)
        assert r2["Hours Worked"] == pytest.approx(4.0)

    def test_empty_input(self, app):
        panch = pd.DataFrame(columns=["Emp Code", "Log Date", "AttState", "Date"])
        result = app.compute_daily_hours(panch)
        assert result.empty
        assert "Hours Worked" in result.columns


# ══════════════════════════════════════════════════════════════════════════════
# detect_shift  (±60-min buffer around scheduled IN time)
# ══════════════════════════════════════════════════════════════════════════════

class TestDetectShift:

    def _ts(self, h, m=0):
        return pd.Timestamp(f"2026-04-01 {h:02d}:{m:02d}:00")

    # NUR: Morning IN=07:00 window 06:00–08:00
    def test_nurse_morning_on_time(self, app):
        assert app.detect_shift("NUR", self._ts(7, 0)) == "Morning"

    def test_nurse_morning_early_edge(self, app):
        assert app.detect_shift("NUR", self._ts(6, 0)) == "Morning"

    def test_nurse_morning_late_edge(self, app):
        assert app.detect_shift("NUR", self._ts(8, 0)) == "Morning"

    def test_nurse_morning_just_outside_window(self, app):
        assert app.detect_shift("NUR", self._ts(8, 1)) is None

    # NUR: Evening IN=13:00 window 12:00–14:00
    def test_nurse_evening(self, app):
        assert app.detect_shift("NUR", self._ts(13, 0)) == "Evening"

    def test_nurse_evening_early_edge(self, app):
        assert app.detect_shift("NUR", self._ts(12, 0)) == "Evening"

    # NUR: Night IN=19:00 window 18:00–20:00
    def test_nurse_night(self, app):
        assert app.detect_shift("NUR", self._ts(18, 50)) == "Night"

    def test_nurse_night_late_edge(self, app):
        assert app.detect_shift("NUR", self._ts(20, 0)) == "Night"

    # XRAY: Night IN=21:00 window 20:00–22:00
    def test_xray_night(self, app):
        assert app.detect_shift("XRAY", self._ts(21, 0)) == "Night"

    def test_xray_morning_in_window(self, app):
        # Morning IN=09:00 window 08:00–10:00
        assert app.detect_shift("XRAY", self._ts(9, 30)) == "Morning"

    # GEN: Gen2 IN=10:00 ws=09:00 we=11:00; Gen IN=11:00 ws=10:00 we=12:00
    # Gen2 listed first → wins when both windows overlap at 10:30
    def test_gen_gen2_wins_overlap(self, app):
        result = app.detect_shift("GEN", self._ts(10, 30))
        assert result == "Gen 2"

    def test_unknown_shift_group_returns_none(self, app):
        assert app.detect_shift("UNKNOWN", self._ts(8, 0)) is None

    def test_nat_checkin_returns_none(self, app):
        assert app.detect_shift("NUR", pd.NaT) is None


# ══════════════════════════════════════════════════════════════════════════════
# expected_hours
# ══════════════════════════════════════════════════════════════════════════════

class TestExpectedHours:

    def test_lab_morning_6h(self, app):
        assert app.expected_hours("LAB", "Morning") == pytest.approx(6.0)

    def test_nur_night_12h(self, app):
        # Night: IN=19:00 OUT=07:00 → 12 hours
        assert app.expected_hours("NUR", "Night") == pytest.approx(12.0)

    def test_xray_morning_9h(self, app):
        # Morning: IN=09:00 OUT=18:00 → 9 hours
        assert app.expected_hours("XRAY", "Morning") == pytest.approx(9.0)

    def test_dly_morning_duty_8h(self, app):
        assert app.expected_hours("DLY", "Morning Duty") == pytest.approx(8.0)

    def test_unknown_group_returns_none(self, app):
        assert app.expected_hours("UNKNOWN", "Morning") is None

    def test_unknown_shift_name_returns_none(self, app):
        assert app.expected_hours("NUR", "Afternoon") is None


# ══════════════════════════════════════════════════════════════════════════════
# compute_attendance
# ══════════════════════════════════════════════════════════════════════════════

class TestComputeAttendance:

    def test_present(self, app):
        staff = make_staff([{
            "Emp Code": 1, "Emp Name": "Alice", "Company": "H",
            "Department": "Nurse", "Category": "FTE", "Shift Group": "NUR",
            "Status": "Active", "Emp Type": "Permanent"
        }])
        panch = make_panch([
            (1, "2026-04-01 07:10", "Check-In"),
            (1, "2026-04-01 13:00", "Check-Out"),
        ])
        result = app.compute_attendance(panch, staff, date(2026, 4, 1))
        assert result.iloc[0]["Attendance Status"] == "Present"

    def test_absent_no_punches(self, app):
        staff = make_staff()
        panch = make_panch([
            (1, "2026-04-01 07:00", "Check-In"),
            (1, "2026-04-01 15:00", "Check-Out"),
        ])
        result = app.compute_attendance(panch, staff, date(2026, 4, 2))
        for _, row in result.iterrows():
            assert row["Attendance Status"] == "Absent"

    def test_partial_no_checkout(self, app):
        """Trailing unpaired CI → Partial row in output."""
        staff = make_staff([{
            "Emp Code": 1, "Emp Name": "Alice", "Company": "H",
            "Department": "Nurse", "Category": "FTE", "Shift Group": "NUR",
            "Status": "Active", "Emp Type": "Permanent"
        }])
        # CI with no CO → partial record from compute_daily_hours
        panch = make_panch([
            (1, "2026-04-01 07:10", "Check-In"),
        ])
        result = app.compute_attendance(panch, staff, date(2026, 4, 1))
        assert result.iloc[0]["Attendance Status"] == "Partial (No Check-Out)"

    def test_all_staff_appear_even_without_punches(self, app):
        staff = make_staff()  # Alice(1) + Bob(2)
        panch = make_panch([
            (1, "2026-04-01 07:00", "Check-In"),
            (1, "2026-04-01 13:00", "Check-Out"),
        ])
        result = app.compute_attendance(panch, staff, date(2026, 4, 1))
        emp_codes = set(result["Emp Code"].tolist())
        assert 1 in emp_codes and 2 in emp_codes

    def test_detected_shift_populated(self, app):
        staff = make_staff([{
            "Emp Code": 1, "Emp Name": "Alice", "Company": "H",
            "Department": "Nurse", "Category": "FTE", "Shift Group": "NUR",
            "Status": "Active", "Emp Type": "Permanent"
        }])
        panch = make_panch([
            (1, "2026-04-01 18:50", "Check-In"),
            (1, "2026-04-02 07:00", "Check-Out"),
        ])
        result = app.compute_attendance(panch, staff, date(2026, 4, 1))
        present = result[result["Attendance Status"] == "Present"]
        assert not present.empty
        assert present.iloc[0]["Detected Shift"] == "Night"

    def test_two_sessions_same_day_two_rows(self, app):
        """Nurse does morning + evening: output has two Present rows for same date."""
        staff = make_staff([{
            "Emp Code": 1, "Emp Name": "Alice", "Company": "H",
            "Department": "Nurse", "Category": "FTE", "Shift Group": "NUR",
            "Status": "Active", "Emp Type": "Permanent"
        }])
        panch = make_panch([
            (1, "2026-04-04 09:56", "Check-In"),
            (1, "2026-04-04 13:56", "Check-Out"),
            (1, "2026-04-04 14:56", "Check-In"),
            (1, "2026-04-04 21:56", "Check-Out"),
        ])
        result = app.compute_attendance(panch, staff, date(2026, 4, 4))
        emp_rows = result[result["Emp Code"] == 1]
        assert len(emp_rows) == 2
        shifts = set(emp_rows["Detected Shift"].tolist())
        assert "Morning" in shifts
        assert "Evening" in shifts


# ══════════════════════════════════════════════════════════════════════════════
# day_level_status
# ══════════════════════════════════════════════════════════════════════════════

class TestDayLevelStatus:

    def _att_df(self, rows):
        return pd.DataFrame(rows)

    def test_present_beats_partial(self, app):
        df = self._att_df([
            {"Emp Code": 1, "Date": date(2026, 4, 1), "Attendance Status": "Present"},
            {"Emp Code": 1, "Date": date(2026, 4, 1), "Attendance Status": "Partial (No Check-Out)"},
        ])
        result = app.day_level_status(df)
        assert len(result) == 1
        assert result.iloc[0]["Attendance Status"] == "Present"

    def test_present_beats_absent(self, app):
        df = self._att_df([
            {"Emp Code": 1, "Date": date(2026, 4, 1), "Attendance Status": "Absent"},
            {"Emp Code": 1, "Date": date(2026, 4, 1), "Attendance Status": "Present"},
        ])
        result = app.day_level_status(df)
        assert result.iloc[0]["Attendance Status"] == "Present"

    def test_partial_beats_absent(self, app):
        df = self._att_df([
            {"Emp Code": 1, "Date": date(2026, 4, 1), "Attendance Status": "Absent"},
            {"Emp Code": 1, "Date": date(2026, 4, 1), "Attendance Status": "Partial (No Check-Out)"},
        ])
        result = app.day_level_status(df)
        assert result.iloc[0]["Attendance Status"] == "Partial (No Check-Out)"

    def test_different_employees_kept_separate(self, app):
        df = self._att_df([
            {"Emp Code": 1, "Date": date(2026, 4, 1), "Attendance Status": "Present"},
            {"Emp Code": 2, "Date": date(2026, 4, 1), "Attendance Status": "Absent"},
        ])
        result = app.day_level_status(df)
        assert len(result) == 2

    def test_different_dates_kept_separate(self, app):
        df = self._att_df([
            {"Emp Code": 1, "Date": date(2026, 4, 1), "Attendance Status": "Present"},
            {"Emp Code": 1, "Date": date(2026, 4, 2), "Attendance Status": "Absent"},
        ])
        result = app.day_level_status(df)
        assert len(result) == 2

    def test_empty_input(self, app):
        df = pd.DataFrame(columns=["Emp Code", "Date", "Attendance Status"])
        result = app.day_level_status(df)
        assert result.empty
