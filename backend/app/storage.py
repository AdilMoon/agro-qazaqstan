"""Local disk by default; small durable files in PostgreSQL for the free cloud tier.

The DB references are internal identifiers, never public download URLs. API handlers
must authorize the owning layer/report before invoking these helpers. A transaction
lock enforces the shared quota across concurrently running serverless instances.
"""
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
from sqlalchemy import select, func, text
from . import config
from .db import SessionLocal
from .cloud_models import CloudFile

PREFIX = 'dbfile:'


def file_id(reference):
    if not str(reference).startswith(PREFIX):
        return None
    try:
        return str(UUID(str(reference)[len(PREFIX):]))
    except ValueError:
        raise HTTPException(410, 'Stored file is unavailable') from None


def save_file(db, path):
    if not config.SERVERLESS:
        return str(path)
    path = Path(path)
    size = path.stat().st_size
    if size > config.MAX_UPLOAD:
        raise HTTPException(413, 'Free cloud mode supports files up to 4 MB. Select a smaller area.')
    if db.bind.dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(842612)'))
    used = db.scalar(select(func.coalesce(func.sum(CloudFile.size_bytes), 0)))
    if used + size > config.CLOUD_STORAGE_BYTES:
        raise HTTPException(507, 'Free cloud file quota reached. Remove unused source layers before importing more.')
    item = CloudFile(id=str(uuid4()), content=path.read_bytes(), size_bytes=size)
    db.add(item)
    db.flush()
    # The bytes and owning row commit together; /tmp is never the durable source.
    path.unlink(missing_ok=True)
    return PREFIX + item.id


def read_file(reference):
    identifier = file_id(reference)
    if not identifier:
        if config.SERVERLESS:
            raise HTTPException(410, 'This file must be migrated to cloud storage')
        return Path(reference).read_bytes()
    with SessionLocal() as db:
        content = db.scalar(select(CloudFile.content).where(CloudFile.id == identifier))
        if content is None:
            raise HTTPException(410, 'Stored file is unavailable')
        return content


def size_of(reference):
    identifier = file_id(reference)
    if identifier:
        with SessionLocal() as db:
            return db.scalar(select(CloudFile.size_bytes).where(CloudFile.id == identifier))
    if config.SERVERLESS:
        return None
    try:
        path = Path(reference)
        return path.stat().st_size if path.is_file() else None
    except OSError:
        return None


def delete_file(db, reference):
    identifier = file_id(reference)
    if identifier:
        item = db.get(CloudFile, identifier)
        if item:
            db.delete(item)
    elif not config.SERVERLESS:
        Path(reference).unlink(missing_ok=True)


@contextmanager
def open_raster(reference):
    import rasterio
    if file_id(reference):
        from rasterio.io import MemoryFile
        with MemoryFile(read_file(reference)) as memory:
            with memory.open() as dataset:
                yield dataset
    else:
        if config.SERVERLESS:
            raise HTTPException(410, 'This raster must be migrated to cloud storage')
        with rasterio.open(reference) as dataset:
            yield dataset


def download_file(reference, filename, media_type):
    if not file_id(reference) and not config.SERVERLESS:
        return FileResponse(reference, media_type=media_type, filename=filename)
    from urllib.parse import quote
    return Response(read_file(reference), media_type=media_type,
                    headers={'Content-Disposition': "attachment; filename*=UTF-8''" + quote(filename)})
