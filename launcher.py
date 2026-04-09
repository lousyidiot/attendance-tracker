"""
launcher.py — Entry point for the packaged AttendanceDashboard.exe.

What it does:
  1. On first run, copies the bundled attendance.db to a writable user-data
     directory (%APPDATA%/AttendanceTracker/) so the database persists across
     app updates and is never locked inside the temp extraction folder.
  2. Sets ATTENDANCE_DB_PATH so db.py picks up the correct location.
  3. Starts the Streamlit server (headless, no browser tab from Streamlit).
  4. Opens the default browser to http://localhost:8501 after a short delay.
"""

import os
import sys
import shutil
import threading
import webbrowser
import time
from pathlib import Path


def _base_path() -> Path:
    """Return the directory that contains app.py / db.py / attendance.db."""
    if getattr(sys, "frozen", False):
        # Running inside a PyInstaller bundle — all files are in _MEIPASS
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).parent


def _setup_db() -> Path:
    """
    Resolve the persistent DB path and export it as ATTENDANCE_DB_PATH.

    - Uses %APPDATA%/AttendanceTracker/ on Windows (falls back to ~/ elsewhere).
    - Copies the bundled seed database on first run so the app works out of
      the box even before the user uploads any Excel data.
    """
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    user_dir = Path(appdata) / "AttendanceTracker"
    user_dir.mkdir(parents=True, exist_ok=True)

    user_db = user_dir / "attendance.db"
    if not user_db.exists():
        bundled_db = _base_path() / "attendance.db"
        if bundled_db.exists():
            shutil.copy2(bundled_db, user_db)

    os.environ["ATTENDANCE_DB_PATH"] = str(user_db)
    return user_db


def _open_browser(port: int = 8501, delay: float = 3.0) -> None:
    time.sleep(delay)
    webbrowser.open(f"http://localhost:{port}")


def main() -> None:
    _setup_db()

    base = _base_path()
    app_script = str(base / "app.py")

    # Make sure app.py can import db.py (and any other siblings)
    if str(base) not in sys.path:
        sys.path.insert(0, str(base))

    port = 8501
    threading.Thread(target=_open_browser, args=(port,), daemon=True).start()

    from streamlit.web import bootstrap  # noqa: PLC0415

    bootstrap.run(
        app_script,
        "",   # command_line string (unused)
        [],   # sys.argv passthrough
        {
            "server.port": port,
            "server.headless": True,
            "browser.gatherUsageStats": False,
            "server.enableCORS": False,
        },
    )


if __name__ == "__main__":
    main()
