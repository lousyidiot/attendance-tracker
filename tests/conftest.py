"""
tests/conftest.py
─────────────────
Sets up Streamlit + db mocks, then loads app.py so its pure helper
functions are available to tests.

Key challenge
─────────────
app.py calls st.stop() at the module level (when the DB is empty).
Normally Python removes a partially-executed module from sys.modules
when an exception escapes — so sys.modules.get("app") would be None.

Fix: use importlib to manually register the module object BEFORE
executing app.py's body.  That bypasses the standard import cleanup,
and the module object (with all helper functions defined before
st.stop() is called) stays alive.
"""

import sys
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock
import pandas as pd
import pytest


# ── 1. Streamlit mock ─────────────────────────────────────────────────────────

class _StopExecution(BaseException):
    """Sentinel raised by the mocked st.stop() so app.py halts cleanly."""


_st = MagicMock()

# @st.cache_data(ttl=...) must be a pass-through decorator that also
# exposes .clear() so load_data_from_db.clear() doesn't crash.
def _cache_data(**kwargs):
    def decorator(fn):
        fn.clear = lambda: None
        return fn
    return decorator

_st.cache_data = _cache_data
_st.stop.side_effect = _StopExecution()

sys.modules["streamlit"] = _st


# ── 2. db mock ────────────────────────────────────────────────────────────────

_empty_staff = pd.DataFrame(
    columns=["Emp Code", "Emp Name", "Company", "Department",
             "Category", "Shift Group", "Status", "Emp Type"]
)
_empty_panch = pd.DataFrame(
    columns=["Log Date", "Device", "Direction", "WorkCode", "Emp Code",
             "Emp Name", "Location", "Status", "Emp Type", "AttState",
             "Verify Mode", "Entry Status", "Photo", "Date", "Time", "Hour"]
)

_db = MagicMock()
_db.load_staff.return_value   = _empty_staff
_db.load_panch.return_value   = _empty_panch
_db.load_shifts.return_value  = pd.DataFrame()
_db.get_upload_log.return_value = pd.DataFrame()
_db.init_db.return_value      = None
_db.DB_PATH                   = ":memory:"

sys.modules["db"] = _db


# ── 3. Load app.py without triggering Python's module-cleanup ─────────────────

_APP_PATH = Path(__file__).parent.parent / "app.py"

_spec       = importlib.util.spec_from_file_location("app", _APP_PATH)
_app_module = importlib.util.module_from_spec(_spec)

# Register BEFORE exec so Python's cleanup cannot remove it on exception
sys.modules["app"] = _app_module

try:
    _spec.loader.exec_module(_app_module)   # runs app.py body
except _StopExecution:
    pass    # expected: st.stop() was called because DB is empty
            # all helper functions defined above that call are loaded ✓


# ── 4. Pytest fixture ─────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def app():
    """Return the app module with all pure helper functions available."""
    return _app_module
