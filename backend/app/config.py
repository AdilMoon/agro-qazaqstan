"""Environment configuration. Development is loopback-only; production fails closed."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv('DATA_DIR', str(ROOT / 'data'))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.getenv('DATABASE_URL', f'sqlite:///{DATA / "agro.db"}')
PRODUCTION = os.getenv('APP_ENV', 'development') == 'production'
DEMO = os.getenv('DEMO_MODE', 'false' if PRODUCTION else 'true').lower() == 'true'
SECRET = os.getenv('SECRET_KEY', 'local-development-only-change-before-deploying')
ORIGIN = os.getenv('APP_ORIGIN', 'http://127.0.0.1:5173')
REDIS_URL = os.getenv('REDIS_URL', '')
GEOSERVER_URL = os.getenv('GEOSERVER_URL', '')
MAX_UPLOAD = 50 * 1024 * 1024
if PRODUCTION:
    if len(SECRET) < 40 or SECRET.startswith('local-'):
        raise RuntimeError('Production requires a random SECRET_KEY of at least 40 characters')
    if not DATABASE_URL.startswith('postgresql') or not REDIS_URL:
        raise RuntimeError('Production requires PostgreSQL/PostGIS and Redis')
    if not ORIGIN.startswith('https://') or DEMO:
        raise RuntimeError('Production requires HTTPS and DEMO_MODE=false')
