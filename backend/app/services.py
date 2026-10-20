from datetime import datetime
from sqlalchemy import select, and_, or_, true
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from fastapi import HTTPException
from .models import Counter, AuditLog, Layer

def code(db, prefix):
    """Atomic, transaction-scoped counter; safe with concurrent workers."""
    insert = pg_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert
    stmt = insert(Counter).values(prefix=prefix, value=1)
    stmt = stmt.on_conflict_do_update(index_elements=['prefix'], set_={'value': Counter.value + 1}).returning(Counter.value)
    number = db.execute(stmt).scalar_one()
    return f'{prefix}-{number:03d}'

def dated(prefix): return f'{prefix}-{datetime.now().strftime("%Y%m%d")}'

def audit(db, user, action, object_code='', **details):
    db.add(AuditLog(actor_id=user.id if user else None, action=action, object_code=object_code, details=details))

def allowed_levels(user):
    if not user: return ['PUB']
    return {'ADM':['PUB','INT','RES','CONF'], 'ANL':['PUB','INT','RES'], 'FRM':['PUB','INT'], 'GST':['PUB']}[user.role]

def layer_visibility(user):
    if not user: return Layer.access == 'PUB'
    if user.role == 'ADM': return true()
    return or_(Layer.access == 'PUB', and_(
        Layer.access.in_(allowed_levels(user)),
        or_(Layer.workspace_id == getattr(user, 'workspace_id', '__no_workspace__'),
            and_(Layer.workspace_id.is_(None), Layer.owner_id == user.id))))


def visible_layers(user): return select(Layer).where(layer_visibility(user))


def get_layer(db, layer_id, user, write=False):
    layer = db.scalar(visible_layers(user).where(Layer.id == layer_id))
    if not layer: raise HTTPException(404, 'Layer not found')
    if write:
        if not user or user.role == 'GST': raise HTTPException(403, 'Insufficient permissions')
        if user.role != 'ADM':
            from .tenancy import require_editor
            require_editor(user)
            if layer.workspace_id != getattr(user, 'workspace_id', None):
                if layer.workspace_id is not None or layer.owner_id != user.id:
                    raise HTTPException(403, 'Cannot modify another workspace')
            if layer.owner_id != user.id and getattr(user, 'workspace_role', None) not in ('owner', 'manager'):
                raise HTTPException(403, 'Only the owner or workspace manager can modify this layer')
    return layer

def public_layer(layer, count=0, area=0):
    return dict(id=layer.id, code=layer.code, name=layer.name, kind=layer.kind, access=layer.access,
        description=layer.description, region=layer.region, metadata=layer.metadata_json, demo=layer.demo,
        workspace_id=layer.workspace_id, revision=layer.revision, owner_id=layer.owner_id, created_at=layer.created_at.isoformat(), feature_count=count, area_ha=round(area,2))
