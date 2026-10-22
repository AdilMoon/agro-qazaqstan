"""Environment configuration. Development is loopback-only; production fails closed."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVERLESS = os.getenv('AGRO_SERVERLESS', 'false').lower() == 'true'
DATA = Path(os.getenv('DATA_DIR', '/tmp/agro' if SERVERLESS else str(ROOT / 'data'))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.getenv('DATABASE_URL', f'sqlite:///{DATA / "agro.db"}')
PRODUCTION = os.getenv('APP_ENV', 'development') == 'production'
DEMO = os.getenv('DEMO_MODE', 'false' if PRODUCTION else 'true').lower() == 'true'
SECRET = os.getenv('SECRET_KEY', 'local-development-only-change-before-deploying')
ORIGIN = os.getenv('APP_ORIGIN', 'http://127.0.0.1:5173')
REDIS_URL = os.getenv('REDIS_URL', '')
GEOSERVER_URL = os.getenv('GEOSERVER_URL', '')
REGISTRATION_MODE = os.getenv('REGISTRATION_MODE', 'email')
if REGISTRATION_MODE not in ('email', 'open', 'disabled'):
    raise RuntimeError('REGISTRATION_MODE must be email, open or disabled')
MAX_UPLOAD = (4 if SERVERLESS else 50) * 1024 * 1024
CLOUD_STORAGE_BYTES = 100 * 1024 * 1024
if SERVERLESS and (not PRODUCTION or not DATABASE_URL.startswith('postgresql') or REDIS_URL):
    raise RuntimeError('Serverless mode requires production PostgreSQL and request-scoped processing without Redis')
if PRODUCTION:
    if len(SECRET) < 40 or SECRET.startswith('local-'):
        raise RuntimeError('Production requires a random SECRET_KEY of at least 40 characters')
    if not DATABASE_URL.startswith('postgresql') or (not SERVERLESS and not REDIS_URL):
        raise RuntimeError('Production requires PostgreSQL/PostGIS and Redis')
    if not ORIGIN.startswith('https://') or DEMO:
        raise RuntimeError('Production requires HTTPS and DEMO_MODE=false')
