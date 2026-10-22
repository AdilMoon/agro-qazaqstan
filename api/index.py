"""Vercel ASGI entry point. Local launches continue to use app.main directly."""
import os
import sys
import ctypes
from pathlib import Path

root = Path(__file__).resolve().parents[1]
native = root / 'backend' / 'native' / 'libexpat.so.1'
if native.exists():
    ctypes.CDLL(str(native), mode=ctypes.RTLD_GLOBAL)
sys.path.insert(0, str(root / 'backend'))
os.environ.setdefault('AGRO_SERVERLESS', 'true')
os.environ.setdefault('APP_ENV', 'production')
os.environ.setdefault('DEMO_MODE', 'false')
os.environ.setdefault('DATA_DIR', '/tmp/agro')

from app.main import app  # noqa: E402,F401
