import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import io
import db as database

st.set_page_config(
    page_title="Staff Attendance Dashboard",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ── Custom CSS ──────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500;600;700&family=DM+Mono:wght@400;500&display=swap');

html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }

.main { background: #f0f4f8; }

.metric-card {
    background: white;
    border-radius: 14px;
    padding: 20px 24px;
    border-left: 4px solid #4361ee;
    box-shadow: 0 2px 12px rgba(0,0,0,0.06);
    margin-bottom: 12px;
}
.metric-card.green  { border-left-color: #2ec4b6; }
.metric-card.red    { border-left-color: #e63946; }
.metric-card.orange { border-left-color: #f4a261; }
.metric-card.purple { border-left-color: #7b2d8b; }

.metric-label { font-size: 12px; font-weight: 600; color: #8492a6; text-transform: uppercase; letter-spacing: 0.8px; }
.metric-value { font-size: 32px; font-weight: 700; color: #1a202c; line-height: 1.1; margin-top: 4px; }
.metric-sub   { font-size: 12px; color: #a0aec0; margin-top: 2px; }

.section-header {
    font-size: 15px; font-weight: 700; color: #2d3748;
    padding: 8px 0 4px; border-bottom: 2px solid #e2e8f0;
    margin-bottom: 16px; text-transform: uppercase; letter-spacing: 0.6px;
}
.badge-present  { background:#d1fae5; color:#065f46; padding:2px 10px; border-radius:20px; font-size:12px; font-weight:600; }
.badge-absent   { background:#fee2e2; color:#991b1b; padding:2px 10px; border-radius:20px; font-size:12px; font-weight:600; }
.badge-partial  { background:#fef3c7; color:#92400e; padding:2px 10px; border-radius:20px; font-size:12px; font-weight:600; }
.badge-late     { background:#ede9fe; color:#5b21b6; padding:2px 10px; border-radius:20px; font-size:12px; font-weight:600; }

.upload-box {
    border: 2px dashed #cbd5e0; border-radius: 12px;
    padding: 28px; text-align: center; background: #f7fafc;
    transition: all 0.2s;
}
.stDataFrame { border-radius: 10px; overflow: hidden; }
div[data-testid="stSidebar"] { background: #1a202c; }
div[data-testid="stSidebar"] * { color: #e2e8f0 !important; }
div[data-testid="stSidebar"] .stSelectbox label,
div[data-testid="stSidebar"] .stDateInput label { color: #a0aec0 !important; font-size: 12px !important; }
</style>
""", unsafe_allow_html=True)


# ── Helper Functions ─────────────────────────────────────────────────────────

def _robust_parse_dates(series: pd.Series) -> pd.Series:
    """
    Parse a mixed-format date series from biometric Excel exports.

    Handles the common case where 24-hour times are suffixed with AM/PM
    (e.g. "04/04/2026 14:56:00 AM") which is invalid and causes
    pd.to_datetime to silently return NaT.

    Strategy:
      1. Try standard parsing with dayfirst=True (DD/MM/YYYY).
      2. For rows still NaT, strip trailing AM/PM and retry.
      3. For rows still NaT, try dayfirst=False as a last resort.
    """
    parsed = pd.to_datetime(series, errors='coerce', dayfirst=True)

    nat_mask = parsed.isna() & series.notna()
    if nat_mask.any():
        # Strip " AM" / " PM" suffix (case-insensitive) that biometric exports
        # sometimes append to 24-hour times like "14:56:00 AM"
        cleaned = (
            series[nat_mask]
            .astype(str)
            .str.replace(r'\s+[AaPp][Mm]$', '', regex=True)
            .str.strip()
        )
        reparsed = pd.to_datetime(cleaned, errors='coerce', dayfirst=True)
        parsed[nat_mask] = reparsed

        # Final pass: try dayfirst=False for anything still unparsed
        still_nat = parsed.isna() & series.notna()
        if still_nat.any():
            cleaned2 = (
                series[still_nat]
                .astype(str)
                .str.replace(r'\s+[AaPp][Mm]$', '', regex=True)
                .str.strip()
            )
            parsed[still_nat] = pd.to_datetime(cleaned2, errors='coerce', dayfirst=False)

    return parsed


@st.cache_data(ttl=300)
def load_data_from_db():
    database.init_db()
    staff_df = database.load_staff()
    panch_df = database.load_panch()
    shifts_df = database.load_shifts()
    return staff_df, panch_df, shifts_df

# ── Shift Configuration ───────────────────────────────────────────────────────
# Each entry: window_start / window_end are minutes-since-midnight.
# Duty is assigned when the employee's Check-In falls inside that window.
# night=True means the OUT time is on the following calendar day.
def _hm(h, m=0):
    return h * 60 + m

# Buffer (minutes) applied around each shift's scheduled IN time for detection.
SHIFT_BUFFER_MIN = 60

SHIFT_CONFIG = {
    'DLY': [
        {'name': 'Morning Duty', 'in': _hm(7),  'out': _hm(15), 'night': False},
        {'name': 'Day Duty',     'in': _hm(11), 'out': _hm(19), 'night': False},
    ],
    'LAB': [
        {'name': 'Night',   'in': _hm(19), 'out': _hm(7),  'night': True},
        {'name': 'Morning', 'in': _hm(7),  'out': _hm(13), 'night': False},
        {'name': 'Evening', 'in': _hm(13), 'out': _hm(19), 'night': False},
    ],
    'NUR': [
        {'name': 'Night',   'in': _hm(19), 'out': _hm(7),  'night': True},
        {'name': 'Morning', 'in': _hm(7),  'out': _hm(13), 'night': False},
        {'name': 'Evening', 'in': _hm(13), 'out': _hm(19), 'night': False},
    ],
    'RCM': [
        {'name': 'Night',   'in': _hm(19), 'out': _hm(7),  'night': True},
        {'name': 'Morning', 'in': _hm(7),  'out': _hm(15), 'night': False},
        {'name': 'Evening', 'in': _hm(10), 'out': _hm(19), 'night': False},
    ],
    'XRAY': [
        {'name': 'Night',   'in': _hm(21), 'out': _hm(9),  'night': True},
        {'name': 'Morning', 'in': _hm(9),  'out': _hm(18), 'night': False},
        {'name': 'Evening', 'in': _hm(13), 'out': _hm(21), 'night': False},
    ],
    'GEN': [
        {'name': 'Gen 2', 'in': _hm(10), 'out': _hm(18), 'night': False},
        {'name': 'Gen',   'in': _hm(11), 'out': _hm(19), 'night': False},
    ],
    'REC': [
        {'name': 'Night',   'in': _hm(19), 'out': _hm(7),  'night': True},
        {'name': 'Morning', 'in': _hm(7),  'out': _hm(13), 'night': False},
        {'name': 'Evening', 'in': _hm(11), 'out': _hm(19), 'night': False},
    ],
}

def detect_shift(shift_group, checkin_dt, buffer_min=SHIFT_BUFFER_MIN):
    """
    Return the shift name whose scheduled IN time is within ±buffer_min
    of the actual check-in time. First match wins.
    """
    if pd.isna(checkin_dt) or shift_group not in SHIFT_CONFIG:
        return None
    t = checkin_dt.hour * 60 + checkin_dt.minute
    for s in SHIFT_CONFIG[shift_group]:
        if (s['in'] - buffer_min) <= t <= (s['in'] + buffer_min):
            return s['name']
    return None

def expected_hours(shift_group, shift_name):
    """Return the scheduled hours for a named shift, or None."""
    if not shift_group or not shift_name or shift_group not in SHIFT_CONFIG:
        return None
    for s in SHIFT_CONFIG[shift_group]:
        if s['name'] == shift_name:
            duration = (s['out'] - s['in']) % (24 * 60)  # handles overnight
            return round(duration / 60, 2)
    return None


def compute_daily_hours(panch_df):
    """
    Return one record per CI→CO pair per employee.

    Rules:
      - Punches sorted chronologically per employee, paired sequentially (CI → CO).
      - Each pair is its own row — hours are NOT summed across sessions on the same day.
      - Date is always the CHECK-IN date (night-shift safe).
      - A trailing unpaired CI becomes a _partial row (no CO, no hours).
      - A CO with no preceding CI is ignored.

    Example — nurse does morning then evening on same day:
      CI 07:00 → CO 13:00  →  row 1: Date=Day1, hours=6h, shift=Morning
      CI 13:00 → CO 19:00  →  row 2: Date=Day1, hours=6h, shift=Evening
    """
    records = []

    for emp, grp in panch_df.groupby('Emp Code'):
        grp = grp.sort_values('Log Date').reset_index(drop=True)
        ci = None
        for _, row in grp.iterrows():
            if row['AttState'] == 'Check-In':
                if ci is None:          # only latch a new CI when we're not already in a shift
                    ci = row['Log Date']
            elif row['AttState'] == 'Check-Out':
                if ci is not None:
                    co = row['Log Date']
                    records.append({
                        'Emp Code':     emp,
                        'Date':         ci.date(),  # credited to CI date
                        'Check In':     ci,
                        'Check Out':    co,
                        'Hours Worked': round((co - ci).total_seconds() / 3600, 2),
                        '_partial':     False,
                    })
                    ci = None           # ready for the next session

        # Trailing unpaired CI → partial record
        if ci is not None:
            records.append({
                'Emp Code':     emp,
                'Date':         ci.date(),
                'Check In':     ci,
                'Check Out':    pd.NaT,
                'Hours Worked': None,
                '_partial':     True,
            })

    if not records:
        return pd.DataFrame(columns=['Emp Code','Date','Check In','Check Out','Hours Worked','_partial'])

    return pd.DataFrame(records).sort_values(['Emp Code','Date','Check In']).reset_index(drop=True)


def day_level_status(att_df):
    """
    Collapse a per-session attendance DataFrame to one row per (Emp Code, Date),
    keeping the best status: Present > Partial > Absent.
    Used for metric counting so double-shift employees aren't double-counted.
    """
    if att_df.empty:
        return att_df
    priority = {'Present': 0, 'Partial (No Check-Out)': 1, 'Absent': 2}
    df = att_df.copy()
    df['_pri'] = df['Attendance Status'].map(priority).fillna(2).astype(int)
    df = df.sort_values('_pri').drop_duplicates(subset=['Emp Code', 'Date'], keep='first')
    return df.drop(columns='_pri')



def compute_attendance(panch_df, staff_df, date_filter=None):
    daily = compute_daily_hours(panch_df)

    if date_filter:
        daily = daily[daily['Date'] == date_filter]

    att = staff_df[['Emp Code','Emp Name','Department','Category','Shift Group','Emp Type']].merge(
        daily, on='Emp Code', how='left'
    )

    if date_filter:
        att['Date'] = att['Date'].fillna(date_filter)

    def status(row):
        if pd.isna(row['Check In']) and pd.isna(row['Check Out']):
            return 'Absent'
        if row.get('_partial', False) or pd.isna(row['Check Out']):
            return 'Partial (No Check-Out)'
        return 'Present'

    att['Attendance Status'] = att.apply(status, axis=1)
    att = att.drop(columns=['_partial'], errors='ignore')

    att['Detected Shift'] = att.apply(
        lambda r: detect_shift(r['Shift Group'], r['Check In']), axis=1
    )
    att['Expected Hours'] = att.apply(
        lambda r: expected_hours(r['Shift Group'], r['Detected Shift']), axis=1
    )

    return att

def to_excel_download(df):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        df.to_excel(writer, index=False)
    return buf.getvalue()

def metric_card(label, value, sub="", color="blue"):
    color_map = {"blue":"","green":" green","red":" red","orange":" orange","purple":" purple"}
    cls = color_map.get(color, "")
    st.markdown(f"""
    <div class="metric-card{cls}">
        <div class="metric-label">{label}</div>
        <div class="metric-value">{value}</div>
        {'<div class="metric-sub">'+sub+'</div>' if sub else ''}
    </div>""", unsafe_allow_html=True)


# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🏥 Attendance\n### Dashboard")
    st.markdown("---")
    st.markdown("#### 🧭 Navigation")
    page = st.radio("", ["📊 Overview", "👤 Employee Detail", "🏢 Department Report",
                         "⏱️ Hours Worked", "📤 Export Report",
                         "📥 Upload Data"], label_visibility="collapsed")

# ── Load Data from DB ────────────────────────────────────────────────────────
try:
    staff_df, panch_df, shifts_df = load_data_from_db()
except Exception as e:
    st.error(f"Could not load database: {e}")
    st.stop()

if staff_df.empty or panch_df.empty:
    if page != "📥 Upload Data":
        st.markdown("""
        <div style='text-align:center; padding: 80px 40px;'>
            <div style='font-size:56px; margin-bottom:16px;'>🏥</div>
            <h2 style='color:#2d3748; font-weight:700;'>Staff Attendance Dashboard</h2>
            <p style='color:#718096; font-size:16px; max-width:500px; margin:0 auto 32px;'>
                No data found in the database. Use the
                <strong>Upload Data</strong> page in the sidebar to load your Excel files.
            </p>
        </div>
        """, unsafe_allow_html=True)
        st.stop()

if page != "📥 Upload Data":
    all_dates  = sorted(panch_df['Date'].unique())
    date_min   = min(all_dates)
    date_max   = max(all_dates)

    # Sidebar date filter
    with st.sidebar:
        st.markdown("---")
        st.markdown("#### 📆 Date Range")
        sel_date_from = st.date_input("From", value=date_min, min_value=date_min, max_value=date_max)
        sel_date_to   = st.date_input("To",   value=date_max, min_value=date_min, max_value=date_max)

        st.markdown("#### 🏢 Department")
        depts = ["All"] + sorted(staff_df['Department'].dropna().unique().tolist())
        sel_dept = st.selectbox("", depts, label_visibility="collapsed")

    # ── Filter helpers ────────────────────────────────────────────────────────
    def filtered_panch():
        df = panch_df.copy()
        df = df[(df['Date'] >= sel_date_from) & (df['Date'] <= sel_date_to)]
        return df

    def filtered_staff():
        df = staff_df.copy()
        if sel_dept != "All":
            df = df[df['Department'] == sel_dept]
        return df

# ── PAGE: Overview ────────────────────────────────────────────────────────────
if page == "📊 Overview":
    st.markdown("## 📊 Attendance Overview")

    fstaff = filtered_staff()
    fpanch = filtered_panch()

    # date range attendance
    att_all = []
    for d in pd.date_range(sel_date_from, sel_date_to):
        att = compute_attendance(fpanch, fstaff, d.date())
        att['Date'] = d.date()
        att_all.append(att)
    att_df = pd.concat(att_all, ignore_index=True) if att_all else pd.DataFrame()

    # Collapse to one row per (employee, day) for counting — prevents
    # double-shift employees from being counted twice
    att_day = day_level_status(att_df) if not att_df.empty else att_df

    total_emp   = len(fstaff)
    total_days  = (sel_date_to - sel_date_from).days + 1
    present_ct  = len(att_day[att_day['Attendance Status']=='Present']) if not att_day.empty else 0
    absent_ct   = len(att_day[att_day['Attendance Status']=='Absent'])  if not att_day.empty else 0
    partial_ct  = len(att_day[att_day['Attendance Status'].str.startswith('Partial')]) if not att_day.empty else 0
    att_pct     = round(present_ct / max((present_ct+absent_ct+partial_ct),1) * 100, 1)

    c1,c2,c3,c4,c5 = st.columns(5)
    with c1: metric_card("Total Staff",     total_emp,   f"{sel_dept if sel_dept!='All' else 'All Depts'}", "blue")
    with c2: metric_card("Present Records", present_ct,  f"{att_pct}% attendance rate", "green")
    with c3: metric_card("Absent Records",  absent_ct,   "No punch on record", "red")
    with c4: metric_card("Partial Records", partial_ct,  "Missing check-out", "orange")
    with c5: metric_card("Days Covered",    total_days,  f"{date_min} → {date_max}", "purple")

    st.markdown("---")

    if not att_day.empty:
        c1, c2 = st.columns([1.4, 1])

        with c1:
            st.markdown('<div class="section-header">Daily Attendance Trend</div>', unsafe_allow_html=True)
            daily = att_day.groupby(['Date','Attendance Status']).size().unstack(fill_value=0).reset_index()
            st.bar_chart(daily.set_index('Date'))

        with c2:
            st.markdown('<div class="section-header">By Department</div>', unsafe_allow_html=True)
            dept_att = att_day[att_day['Attendance Status']=='Present'].groupby('Department').size().sort_values(ascending=False)
            st.bar_chart(dept_att)


# ── PAGE: Employee Detail ─────────────────────────────────────────────────────
elif page == "👤 Employee Detail":
    st.markdown("## 👤 Employee Detail")

    fstaff = filtered_staff()
    fpanch = filtered_panch()

    emp_options = fstaff.sort_values('Emp Name')[['Emp Code','Emp Name']].drop_duplicates()
    emp_labels  = {f"{row['Emp Code']} – {row['Emp Name']}": row['Emp Code'] for _, row in emp_options.iterrows()}

    sel_emp_label = st.selectbox("Select Employee", list(emp_labels.keys()))
    sel_emp_code  = emp_labels[sel_emp_label]

    emp_info  = fstaff[fstaff['Emp Code']==sel_emp_code].iloc[0]
    emp_panch = fpanch[fpanch['Emp Code']==sel_emp_code].sort_values('Log Date')

    ci1,ci2,ci3,ci4 = st.columns(4)
    with ci1: metric_card("Department", emp_info['Department'], "", "blue")
    with ci2: metric_card("Category",   emp_info['Category'],   "", "green")
    with ci3: metric_card("Shift",      emp_info['Shift Group'], "", "purple")
    with ci4: metric_card("Emp Type",   emp_info['Emp Type'],    "", "orange")

    st.markdown("---")
    st.markdown('<div class="section-header">Daily Punch Records</div>', unsafe_allow_html=True)

    # Build daily summary using compute_daily_hours so night-shift
    # CI/CO pairs that span midnight are handled correctly.
    emp_shift_group = emp_info['Shift Group']
    emp_daily = compute_daily_hours(emp_panch)
    emp_daily = emp_daily[
        (emp_daily['Date'] >= sel_date_from) & (emp_daily['Date'] <= sel_date_to)
    ].reset_index(drop=True)

    # One row per shift session; absent dates added separately
    worked_dates = set(emp_daily['Date'])
    all_range_dates = {d.date() for d in pd.date_range(sel_date_from, sel_date_to)}
    absent_dates = all_range_dates - worked_dates

    rows = []
    for _, r in emp_daily.iterrows():
        ci = r['Check In']
        co = r['Check Out']
        hw = r['Hours Worked']
        status = 'Partial' if (r['_partial'] or pd.isna(co)) else 'Present'
        shift_name = detect_shift(emp_shift_group, ci)
        exp_h = expected_hours(emp_shift_group, shift_name)
        rows.append({
            'Date':           r['Date'],
            'Detected Shift': shift_name or '—',
            'Check In':       ci.strftime('%H:%M:%S') if pd.notna(ci) else '—',
            'Check Out':      co.strftime('%H:%M:%S') if pd.notna(co) else '—',
            'Hours Worked':   f"{hw:.2f}" if pd.notna(hw) else '—',
            'Expected Hours': f"{exp_h:.2f}" if exp_h else '—',
            'Status':         status,
        })

    for d in sorted(absent_dates):
        rows.append({
            'Date': d, 'Detected Shift': '—', 'Check In': '—',
            'Check Out': '—', 'Hours Worked': '—', 'Expected Hours': '—',
            'Status': 'Absent',
        })

    emp_summary = pd.DataFrame(rows).sort_values(['Date', 'Check In']).reset_index(drop=True)

    def color_status(val):
        if val == 'Present': return 'background-color:#d1fae5;color:#065f46'
        if val == 'Absent':  return 'background-color:#fee2e2;color:#991b1b'
        return 'background-color:#fef3c7;color:#92400e'

    styled = emp_summary.style.applymap(color_status, subset=['Status'])
    st.dataframe(styled, use_container_width=True, hide_index=True)

    # Day-level metrics: count unique dates, not sessions
    total_days = len(all_range_dates)
    p_days  = len(worked_dates - absent_dates - {r['Date'] for _, r in emp_daily.iterrows() if r['_partial'] or pd.isna(r['Check Out'])})
    # Present = dates that have at least one complete (non-partial) session
    present_dates = {r['Date'] for _, r in emp_daily.iterrows() if not r['_partial'] and pd.notna(r['Check Out'])}
    partial_dates = worked_dates - present_dates

    s1,s2,s3 = st.columns(3)
    with s1: metric_card("Present Days",  len(present_dates), f"out of {total_days}", "green")
    with s2: metric_card("Absent Days",   len(absent_dates),  f"out of {total_days}", "red")
    with s3: metric_card("Partial Days",  len(partial_dates), "Missing check-out",    "orange")


# ── PAGE: Department Report ───────────────────────────────────────────────────
elif page == "🏢 Department Report":
    st.markdown("## 🏢 Department-wise Report")

    fstaff = filtered_staff()
    fpanch = filtered_panch()

    att_all = []
    for d in pd.date_range(sel_date_from, sel_date_to):
        att = compute_attendance(fpanch, fstaff, d.date())
        att_all.append(att)
    att_df = pd.concat(att_all, ignore_index=True) if att_all else pd.DataFrame()

    if not att_df.empty:
        att_day = day_level_status(att_df)
        dept_grp = att_day.groupby(['Department','Attendance Status']).size().unstack(fill_value=0).reset_index()
        for col in ['Present','Absent','Partial (No Check-Out)']:
            if col not in dept_grp.columns:
                dept_grp[col] = 0
        dept_grp['Total Records'] = dept_grp['Present'] + dept_grp['Absent'] + dept_grp.get('Partial (No Check-Out)', 0)
        dept_grp['Attendance %'] = (dept_grp['Present'] / dept_grp['Total Records'].replace(0,1) * 100).round(1).astype(str) + '%'

        st.dataframe(dept_grp, use_container_width=True, hide_index=True)

        st.markdown("---")
        st.markdown('<div class="section-header">Attendance Rate by Department</div>', unsafe_allow_html=True)
        att_rate = (dept_grp.set_index('Department')['Present'] /
                    dept_grp.set_index('Department')['Total Records'].replace(0,1) * 100).sort_values(ascending=False)
        st.bar_chart(att_rate)


# ── PAGE: Hours Worked ───────────────────────────────────────────────────────
elif page == "⏱️ Hours Worked":
    st.markdown("## ⏱️ Hours Worked")

    fstaff = filtered_staff()
    fpanch = filtered_panch()

    # Build full attendance across date range
    att_all = []
    for d in pd.date_range(sel_date_from, sel_date_to):
        att = compute_attendance(fpanch, fstaff, d.date())
        att['Date'] = pd.to_datetime(d.date())
        att_all.append(att)
    att_df = pd.concat(att_all, ignore_index=True) if att_all else pd.DataFrame()

    if att_df.empty:
        st.info("No data available for the selected range.")
        st.stop()

    att_df['Date'] = pd.to_datetime(att_df['Date'])
    att_df['Week']  = att_df['Date'].dt.to_period('W').apply(lambda r: r.start_time.date())
    att_df['Month'] = att_df['Date'].dt.to_period('M').apply(lambda r: str(r))

    view_mode = st.radio("View by", ["Weekly", "Monthly"], horizontal=True)
    group_col = 'Week' if view_mode == "Weekly" else 'Month'

    tab1, tab2, tab3 = st.tabs(["👥 All Employees", "🔍 Single Employee", "🏢 By Department"])

    # ── Tab 1: All employees pivot ──────────────────────────────────────────
    with tab1:
        st.markdown(f'<div class="section-header">Total Hours per Employee — by {view_mode}</div>', unsafe_allow_html=True)

        pivot = att_df.groupby(['Emp Code', 'Emp Name', 'Department', group_col])['Hours Worked'].sum().reset_index()
        pivot['Hours Worked'] = pivot['Hours Worked'].round(2)
        pivot_table = pivot.pivot_table(
            index=['Emp Code', 'Emp Name', 'Department'],
            columns=group_col,
            values='Hours Worked',
            aggfunc='sum',
            fill_value=0
        ).reset_index()
        pivot_table.columns.name = None

        # Add totals column
        hour_cols = [c for c in pivot_table.columns if c not in ['Emp Code','Emp Name','Department']]
        pivot_table['Total Hours'] = pivot_table[hour_cols].sum(axis=1).round(2)
        pivot_table['Avg Hours/Day'] = (pivot_table['Total Hours'] / max((sel_date_to - sel_date_from).days + 1, 1)).round(2)
        pivot_table = pivot_table.sort_values('Total Hours', ascending=False)

        st.dataframe(pivot_table, use_container_width=True, hide_index=True)

        # Summary metrics
        total_hrs   = pivot_table['Total Hours'].sum()
        avg_per_emp = pivot_table['Total Hours'].mean()
        top_emp     = pivot_table.iloc[0]['Emp Name'] if not pivot_table.empty else '—'
        top_hrs     = pivot_table.iloc[0]['Total Hours'] if not pivot_table.empty else 0

        st.markdown("---")
        m1, m2, m3, m4 = st.columns(4)
        with m1: metric_card("Total Hours (All Staff)", f"{total_hrs:.1f}h", f"across {len(pivot_table)} employees", "blue")
        with m2: metric_card("Avg Hours per Employee",  f"{avg_per_emp:.1f}h", "over selected period", "green")
        with m3: metric_card("Top Contributor",         top_emp, f"{top_hrs:.1f} hrs total", "purple")
        with m4:
            days = (sel_date_to - sel_date_from).days + 1
            metric_card("Expected Hours/Emp", f"{days * 8}h", f"{days} days × 8h shift", "orange")

        st.markdown("---")
        st.markdown(f'<div class="section-header">Hours Trend — {view_mode}</div>', unsafe_allow_html=True)
        trend = att_df.groupby(group_col)['Hours Worked'].sum().reset_index()
        trend.columns = [group_col, 'Total Hours']
        trend[group_col] = trend[group_col].astype(str)
        st.bar_chart(trend.set_index(group_col))

    # ── Tab 2: Single employee ──────────────────────────────────────────────
    with tab2:
        emp_options = fstaff.sort_values('Emp Name')[['Emp Code','Emp Name']].drop_duplicates()
        emp_labels  = {f"{r['Emp Code']} – {r['Emp Name']}": r['Emp Code'] for _, r in emp_options.iterrows()}
        sel_label   = st.selectbox("Select Employee", list(emp_labels.keys()), key="hw_emp")
        sel_code    = emp_labels[sel_label]

        emp_att = att_df[att_df['Emp Code'] == sel_code].copy()
        emp_att['Date_str'] = emp_att['Date'].dt.strftime('%Y-%m-%d')

        # KPIs
        total_e  = emp_att['Hours Worked'].sum()
        days_prs = (emp_att['Attendance Status'] == 'Present').sum()
        avg_day  = emp_att[emp_att['Hours Worked'].notna()]['Hours Worked'].mean()
        days_tot = len(emp_att)

        k1,k2,k3,k4 = st.columns(4)
        with k1: metric_card("Total Hours",       f"{total_e:.1f}h",  "in selected period", "blue")
        with k2: metric_card("Days Present",       days_prs,           f"out of {days_tot}",  "green")
        with k3: metric_card("Avg Hours/Day",      f"{avg_day:.1f}h" if pd.notna(avg_day) else "—", "on days present", "purple")
        with k4:
            deficit = max(0, days_tot * 8 - total_e)
            metric_card("Hour Deficit",  f"{deficit:.1f}h", f"vs {days_tot*8}h expected", "red")

        st.markdown("---")

        # Period breakdown
        period_grp = emp_att.groupby(group_col).agg(
            Hours_Worked=('Hours Worked', 'sum'),
            Days_Present=('Attendance Status', lambda x: (x=='Present').sum()),
            Days_Absent=('Attendance Status',  lambda x: (x=='Absent').sum()),
        ).reset_index()
        period_grp['Hours_Worked'] = period_grp['Hours_Worked'].round(2)
        period_grp[group_col] = period_grp[group_col].astype(str)
        period_grp.columns = [group_col, 'Hours Worked', 'Days Present', 'Days Absent']

        st.markdown(f'<div class="section-header">{view_mode} Breakdown</div>', unsafe_allow_html=True)
        st.dataframe(period_grp, use_container_width=True, hide_index=True)

        st.markdown(f'<div class="section-header">Hours Chart</div>', unsafe_allow_html=True)
        st.bar_chart(period_grp.set_index(group_col)['Hours Worked'])

        # Daily detail
        st.markdown('<div class="section-header">Daily Detail</div>', unsafe_allow_html=True)
        daily_detail = emp_att[['Date_str','Detected Shift','Check In','Check Out','Hours Worked','Expected Hours','Attendance Status']].copy()
        daily_detail['Check In']  = daily_detail['Check In'].apply(lambda x: x.strftime('%H:%M:%S') if pd.notna(x) else '—')
        daily_detail['Check Out'] = daily_detail['Check Out'].apply(lambda x: x.strftime('%H:%M:%S') if pd.notna(x) else '—')
        daily_detail['Hours Worked']   = daily_detail['Hours Worked'].apply(lambda x: f"{x:.2f}" if pd.notna(x) else '—')
        daily_detail['Expected Hours'] = daily_detail['Expected Hours'].apply(lambda x: f"{x:.2f}" if pd.notna(x) else '—')
        daily_detail['Detected Shift'] = daily_detail['Detected Shift'].fillna('—')
        daily_detail.columns = ['Date','Detected Shift','Check In','Check Out','Hours Worked','Expected Hours','Status']

        def color_status(val):
            if val == 'Present': return 'background-color:#d1fae5;color:#065f46'
            if val == 'Absent':  return 'background-color:#fee2e2;color:#991b1b'
            return 'background-color:#fef3c7;color:#92400e'

        st.dataframe(daily_detail.style.applymap(color_status, subset=['Status']), use_container_width=True, hide_index=True)

    # ── Tab 3: Department view ──────────────────────────────────────────────
    with tab3:
        st.markdown(f'<div class="section-header">Hours by Department — {view_mode}</div>', unsafe_allow_html=True)

        dept_pivot = att_df.groupby(['Department', group_col])['Hours Worked'].sum().reset_index()
        dept_pivot['Hours Worked'] = dept_pivot['Hours Worked'].round(2)
        dept_table = dept_pivot.pivot_table(
            index='Department',
            columns=group_col,
            values='Hours Worked',
            aggfunc='sum',
            fill_value=0
        ).reset_index()
        dept_table.columns.name = None
        dept_hour_cols = [c for c in dept_table.columns if c != 'Department']
        dept_table['Total Hours'] = dept_table[dept_hour_cols].sum(axis=1).round(2)
        dept_table = dept_table.sort_values('Total Hours', ascending=False)

        st.dataframe(dept_table, use_container_width=True, hide_index=True)

        st.markdown("---")
        st.markdown('<div class="section-header">Total Hours by Department</div>', unsafe_allow_html=True)
        st.bar_chart(dept_table.set_index('Department')['Total Hours'])


# ── PAGE: Export ──────────────────────────────────────────────────────────────
elif page == "📤 Export Report":
    st.markdown("## 📤 Export Monthly Report")

    fstaff = filtered_staff()
    fpanch = filtered_panch()

    st.markdown("Generates a multi-sheet Excel report covering the selected date range and department.")

    if st.button("🔄 Generate Report", type="primary"):
        with st.spinner("Compiling report…"):
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine='openpyxl') as writer:

                # Sheet 1: Summary per employee
                att_all = []
                for d in pd.date_range(sel_date_from, sel_date_to):
                    att = compute_attendance(fpanch, fstaff, d.date())
                    att['Date'] = d.date()
                    att_all.append(att)
                att_df = pd.concat(att_all, ignore_index=True) if att_all else pd.DataFrame()

                if not att_df.empty:
                    # Monthly summary — use day-level status so double-shift
                    # days are not double-counted
                    att_day = day_level_status(att_df)
                    summary = att_day.groupby(['Emp Code','Emp Name','Department']).agg(
                        Present_Days=('Attendance Status', lambda x: (x=='Present').sum()),
                        Absent_Days=('Attendance Status',  lambda x: (x=='Absent').sum()),
                        Partial_Days=('Attendance Status', lambda x: x.str.startswith('Partial').sum()),
                        Avg_Hours=('Hours Worked', lambda x: round(x.mean(), 2) if x.notna().any() else 0)
                    ).reset_index()
                    total_days = (sel_date_to - sel_date_from).days + 1
                    summary['Total Days'] = total_days
                    summary['Attendance %'] = (summary['Present_Days'] / total_days * 100).round(1)
                    summary.to_excel(writer, sheet_name='Monthly Summary', index=False)

                    # Daily detail
                    detail = att_df[['Date','Emp Code','Emp Name','Department','Detected Shift','Check In','Check Out','Hours Worked','Expected Hours','Attendance Status']].copy()
                    detail['Check In']  = detail['Check In'].apply(lambda x: x.strftime('%H:%M:%S') if pd.notna(x) else '')
                    detail['Check Out'] = detail['Check Out'].apply(lambda x: x.strftime('%H:%M:%S') if pd.notna(x) else '')
                    detail.to_excel(writer, sheet_name='Daily Detail', index=False)

                    # Dept summary
                    dept = att_df.groupby(['Department','Attendance Status']).size().unstack(fill_value=0).reset_index()
                    dept.to_excel(writer, sheet_name='Department Summary', index=False)

                    # Absent list
                    absent = att_df[att_df['Attendance Status']=='Absent'][
                        ['Date','Emp Code','Emp Name','Department','Category']
                    ].sort_values(['Date','Department'])
                    absent.to_excel(writer, sheet_name='Absent Records', index=False)

                    # Weekly hours
                    att_df['Date_dt'] = pd.to_datetime(att_df['Date'])
                    att_df['Week'] = att_df['Date_dt'].dt.to_period('W').apply(lambda r: str(r.start_time.date()))
                    weekly = att_df.groupby(['Emp Code','Emp Name','Department','Week'])['Hours Worked'].sum().round(2).reset_index()
                    weekly_pivot = weekly.pivot_table(index=['Emp Code','Emp Name','Department'], columns='Week', values='Hours Worked', fill_value=0).reset_index()
                    weekly_pivot.columns.name = None
                    wk_cols = [c for c in weekly_pivot.columns if c not in ['Emp Code','Emp Name','Department']]
                    weekly_pivot['Total Hours'] = weekly_pivot[wk_cols].sum(axis=1).round(2)
                    weekly_pivot.to_excel(writer, sheet_name='Weekly Hours', index=False)

                    # Monthly hours
                    att_df['Month'] = att_df['Date_dt'].dt.to_period('M').apply(lambda r: str(r))
                    monthly = att_df.groupby(['Emp Code','Emp Name','Department','Month'])['Hours Worked'].sum().round(2).reset_index()
                    monthly_pivot = monthly.pivot_table(index=['Emp Code','Emp Name','Department'], columns='Month', values='Hours Worked', fill_value=0).reset_index()
                    monthly_pivot.columns.name = None
                    mo_cols = [c for c in monthly_pivot.columns if c not in ['Emp Code','Emp Name','Department']]
                    monthly_pivot['Total Hours'] = monthly_pivot[mo_cols].sum(axis=1).round(2)
                    monthly_pivot.to_excel(writer, sheet_name='Monthly Hours', index=False)

            st.success("✅ Report ready!")
            st.download_button(
                label="📥 Download Excel Report",
                data=buf.getvalue(),
                file_name=f"Attendance_Report_{sel_date_from}_to_{sel_date_to}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )


# ── PAGE: Upload Data ─────────────────────────────────────────────────────────
elif page == "📥 Upload Data":
    st.markdown("## 📥 Upload Data to Database")

    # ── Upload log (shown above the form) ────────────────────────────────────
    with st.expander("📋 Upload History", expanded=False):
        log_df = database.get_upload_log()
        if log_df.empty:
            st.info("No uploads recorded yet.")
        else:
            st.dataframe(log_df, use_container_width=True, hide_index=True)

    st.markdown("---")

    with st.form("upload_form", clear_on_submit=True):
        col1, col2 = st.columns(2)

        with col1:
            data_month = st.selectbox(
                "Data Month",
                options=[
                    f"{y}-{m:02d}"
                    for y in range(2023, datetime.now().year + 2)
                    for m in range(1, 13)
                ],
                index=None,
                placeholder="Select month…",
            )

        with col2:
            uploaded_by = st.text_input("Uploaded By", placeholder="Your name")

        # Mode selector — overwrite is shown but disabled
        st.markdown("**Upload Mode**")
        mode_col1, mode_col2 = st.columns([1, 3])
        with mode_col1:
            mode = st.radio(
                "mode",
                options=["Append"],
                label_visibility="collapsed",
            )
        with mode_col2:
            st.markdown(
                "<span style='color:#a0aec0;font-size:13px;margin-top:6px;display:inline-block;'>"
                "⬜ Overwrite <em>(disabled — contact admin)</em></span>",
                unsafe_allow_html=True,
            )

        st.markdown("---")
        st.markdown("**Excel Files**")
        fc1, fc2, fc3 = st.columns(3)
        with fc1:
            staff_file  = st.file_uploader("Staff Master (staff.xlsx)",          type=["xlsx"])
        with fc2:
            panch_file  = st.file_uploader("Punch Data (Panch_Details.xlsx)",    type=["xlsx"])
        with fc3:
            shift_file  = st.file_uploader("Shift Details (Shift_Details.xlsx)", type=["xlsx"])

        submitted = st.form_submit_button("Upload to Database", type="primary", use_container_width=True)

    if submitted:
        errors = []
        if not data_month:
            errors.append("Select a data month.")
        if not uploaded_by or not uploaded_by.strip():
            errors.append("Enter the uploader name.")
        if not staff_file and not panch_file and not shift_file:
            errors.append("Attach at least one Excel file.")

        if errors:
            for e in errors:
                st.error(e)
        else:
            database.init_db()

            def _find_header_row(raw: bytes, required_cols: list[str], max_scan: int = 5) -> int:
                """
                Scan the first few rows of an Excel file to find which row
                contains the real column headers. Returns the row index to
                pass as `header=` to pd.read_excel.
                """
                for row in range(max_scan):
                    try:
                        probe = pd.read_excel(io.BytesIO(raw), header=row, nrows=0)
                        normalised = [str(c).strip().lower() for c in probe.columns]
                        if all(req.lower() in normalised for req in required_cols):
                            return row
                    except Exception:
                        continue
                return 0  # fallback: treat first row as header

            def _parse_staff_bytes(f) -> pd.DataFrame:
                raw = f.read()
                hdr = _find_header_row(raw, ['emp code', 'emp name'])
                df = pd.read_excel(io.BytesIO(raw), header=hdr)
                df = df.dropna(how='all')
                # Normalise column names to lowercase+underscore for matching
                norm = {c: str(c).strip().lower().replace(' ', '_') for c in df.columns}
                df = df.rename(columns=norm)
                # Keep only the 8 expected columns in order
                col_map = {
                    'emp_code':    ['emp_code','empcode','emp code'],
                    'emp_name':    ['emp_name','empname','emp name'],
                    'company':     ['company'],
                    'department':  ['department','dept'],
                    'category':    ['category'],
                    'shift_group': ['shift_group','shiftgroup','shift group'],
                    'status':      ['status'],
                    'emp_type':    ['emp_type','emptype','emp type'],
                }
                out = {}
                for target, aliases in col_map.items():
                    for a in aliases:
                        if a in df.columns:
                            out[target] = df[a]
                            break
                    else:
                        out[target] = None
                result = pd.DataFrame(out)
                result['emp_code'] = pd.to_numeric(result['emp_code'], errors='coerce')
                return result.dropna(subset=['emp_code'])

            def _parse_panch_bytes(f) -> pd.DataFrame:
                raw = f.read()
                hdr = _find_header_row(raw, ['log date', 'emp code', 'attstate'])
                df = pd.read_excel(io.BytesIO(raw), header=hdr)
                df = df.dropna(how='all')
                norm = {c: str(c).strip().lower().replace(' ', '_') for c in df.columns}
                df = df.rename(columns=norm)
                col_map = {
                    'log_date':     ['log_date','logdate','log date'],
                    'device':       ['device'],
                    'direction':    ['direction'],
                    'work_code':    ['work_code','workcode','work code'],
                    'emp_code':     ['emp_code','empcode','emp code'],
                    'emp_name':     ['emp_name','empname','emp name'],
                    'location':     ['location'],
                    'status':       ['status'],
                    'emp_type':     ['emp_type','emptype','emp type'],
                    'att_state':    ['att_state','attstate','att state'],
                    'verify_mode':  ['verify_mode','verifymode','verify mode'],
                    'entry_status': ['entry_status','entrystatus','entry status'],
                    'photo':        ['photo'],
                }
                out = {}
                for target, aliases in col_map.items():
                    for a in aliases:
                        if a in df.columns:
                            out[target] = df[a]
                            break
                    else:
                        out[target] = None
                result = pd.DataFrame(out)
                result['log_date'] = _robust_parse_dates(result['log_date'])
                result['emp_code'] = pd.to_numeric(result['emp_code'], errors='coerce')
                before = len(result)
                result = result.dropna(subset=['log_date', 'emp_code'])
                dropped = before - len(result)
                if dropped:
                    st.warning(f"Panch: {dropped} rows skipped (unparseable date or emp code).")

                # Normalise AttState from Direction when biometric export is unreliable
                _dir_map = {'in': 'Check-In', 'out': 'Check-Out'}
                if 'direction' in result.columns:
                    derived = result['direction'].str.strip().str.lower().map(_dir_map)
                    mask = derived.notna()
                    result.loc[mask, 'att_state'] = derived[mask]

                result['log_date'] = result['log_date'].dt.strftime('%Y-%m-%d %H:%M:%S')
                return result

            def _parse_shift_bytes(f) -> pd.DataFrame:
                raw = f.read()
                hdr = _find_header_row(raw, ['shift'], max_scan=3)
                df = pd.read_excel(io.BytesIO(raw), header=hdr)
                df = df.dropna(how='all').iloc[:, :2].copy()
                df.columns = ['shift_id', 'shift_name']
                return df

            def _write(df: pd.DataFrame, table: str) -> int:
                import sqlite3 as _sq
                conn = _sq.connect(database.DB_PATH)
                try:
                    df.to_sql(table, conn, if_exists='append', index=False)
                    conn.commit()
                finally:
                    conn.close()
                return len(df)

            rows_staff = rows_panch = rows_shift = None
            files_uploaded = []
            upload_errors = []

            with st.spinner("Uploading…"):
                if staff_file:
                    try:
                        df = _parse_staff_bytes(staff_file)
                        rows_staff = _write(df, 'staff')
                        files_uploaded.append("staff.xlsx")
                    except Exception as ex:
                        upload_errors.append(f"staff.xlsx: {ex}")

                if panch_file:
                    try:
                        df = _parse_panch_bytes(panch_file)
                        rows_panch = _write(df, 'panch_details')
                        files_uploaded.append("Panch_Details.xlsx")
                    except Exception as ex:
                        upload_errors.append(f"Panch_Details.xlsx: {ex}")

                if shift_file:
                    try:
                        df = _parse_shift_bytes(shift_file)
                        rows_shift = _write(df, 'shift_details')
                        files_uploaded.append("Shift_Details.xlsx")
                    except Exception as ex:
                        upload_errors.append(f"Shift_Details.xlsx: {ex}")

            if upload_errors:
                for ue in upload_errors:
                    st.error(ue)

            if files_uploaded:
                database.log_upload(
                    uploaded_by=uploaded_by.strip(),
                    data_month=data_month,
                    mode=mode.lower(),
                    files=files_uploaded,
                    rows_staff=rows_staff,
                    rows_panch=rows_panch,
                    rows_shift=rows_shift,
                )
                # Clear cached data so the rest of the app picks up new rows
                load_data_from_db.clear()

                summary = []
                zero_warn = []
                for label, count in [("staff", rows_staff), ("panch_details", rows_panch), ("shift_details", rows_shift)]:
                    if count is None:
                        continue
                    if count == 0:
                        zero_warn.append(label)
                    summary.append(f"**{label}**: {count} rows")

                if zero_warn:
                    st.error(f"0 rows written for: {', '.join(zero_warn)}. "
                             f"Check that the file has the expected columns "
                             f"(Log Date, Emp Code, AttState for punch data).")
                if any(c for c in [rows_staff, rows_panch, rows_shift] if c):
                    st.success(f"Upload complete — {', '.join(summary)}")
                    st.rerun()