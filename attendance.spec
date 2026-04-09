# -*- mode: python ; coding: utf-8 -*-
#
# attendance.spec — PyInstaller spec for AttendanceDashboard.exe
#
# Build command (run on Windows):
#   pip install pyinstaller
#   pyinstaller attendance.spec
#
# Output: dist/AttendanceDashboard.exe  (~250–350 MB, single file)

from PyInstaller.utils.hooks import collect_all, collect_data_files

# ── Collect Streamlit (source, data files, hidden imports) ──────────────────
st_datas, st_binaries, st_hidden = collect_all("streamlit")

# ── Collect altair (Streamlit's built-in charting engine) ───────────────────
alt_datas, alt_binaries, alt_hidden = collect_all("altair")

# ── Collect pandas & numpy data files (e.g. tzdata, test fixtures) ──────────
pandas_datas = collect_data_files("pandas")
numpy_datas  = collect_data_files("numpy")

# ── Analysis ────────────────────────────────────────────────────────────────
a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=st_binaries + alt_binaries,
    datas=[
        # Application source files (app.py imports db.py at runtime)
        ("app.py",         "."),
        ("db.py",          "."),
        # Seed database — copied to %APPDATA%/AttendanceTracker/ on first run
        ("attendance.db",  "."),
    ]
    + st_datas
    + alt_datas
    + pandas_datas
    + numpy_datas,
    hiddenimports=st_hidden
    + alt_hidden
    + [
        # Standard-library modules that PyInstaller sometimes misses
        "sqlite3",
        "json",
        "pathlib",
        "threading",
        "webbrowser",
        "shutil",
        # Data-science stack
        "pandas",
        "pandas._libs.tslibs.np_datetime",
        "pandas._libs.tslibs.nattype",
        "pandas._libs.tslibs.timedeltas",
        "numpy",
        "openpyxl",
        "openpyxl.styles.alignment",
        "openpyxl.styles.borders",
        "openpyxl.styles.fills",
        "openpyxl.styles.fonts",
        "openpyxl.styles.numbers",
        "openpyxl.styles.protection",
        # Streamlit extras that collect_all sometimes misses
        "streamlit.web.bootstrap",
        "streamlit.web.server",
        "streamlit.runtime.scriptrunner",
        "streamlit.runtime.caching",
        "pkg_resources.py2_compat",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Trim unused heavy packages to keep size reasonable
        "matplotlib",
        "PIL",
        "IPython",
        "notebook",
        "pytest",
        "sphinx",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="AttendanceDashboard",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,          # compress with UPX if available — reduces size ~30%
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,     # no terminal window for end-users
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,         # set to "icon.ico" if you add a custom icon
)
