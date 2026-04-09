# 🏥 Staff Attendance Dashboard

A Streamlit dashboard for analyzing biometric punch-in/out data.

## Setup

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Usage

1. Upload the three files from the **sidebar**:
   - `staff.xlsx` — Employee master list
   - `Shift_Details.xlsx` — Shift configurations
   - `Panch_Details.xlsx` — Biometric punch records

2. Use the **date range** and **department** filters.

3. Navigate across 6 sections:

| Page | Description |
|------|-------------|
| 📊 Overview | KPI cards + daily trend + dept chart |
| 👤 Employee Detail | Per-employee punch history |
| 🏢 Department Report | Dept-wise attendance breakdown |
| 📅 Daily Log | Full punch log for any single day |
| 🚨 Absent Today | Who's absent on a given date |
| 📤 Export Report | Download multi-sheet Excel report |

## Expected File Formats

- **staff.xlsx**: Emp Code, Emp Name, Company, Department, Category, Shift Group, Status, Emp Type
- **Shift_Details.xlsx**: Shift ID, Shift Name
- **Panch_Details.xlsx**: Log Date, Device, Direction, WorkCode, Emp Code, Emp Name, Location, Status, Emp Type, AttState, Verify Mode, Entry Status, Photo