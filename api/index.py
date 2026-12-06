"""Vercel entry point: the same FastAPI app, with writable paths in /tmp and video rendering off."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("CFO_DB", "/tmp/cfo_warehouse.db")  # rebuilt from the fixed seed on cold start (<1 s)
os.environ.setdefault("CFO_REPORTS", "/tmp/cfo_reports")
os.environ.setdefault("CFO_RENDER", "off")
os.environ.setdefault("MPLCONFIGDIR", "/tmp/mpl")  # matplotlib needs a writable cache dir

from cfo_agent.api import app  # noqa: E402,F401
