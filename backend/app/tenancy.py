"""Workspace boundaries. Platform roles are a ceiling, membership narrows them."""
from uuid import uuid5, NAMESPACE_URL
from fastapi import HTTPException
from sqlalchemy import select
from .models import Workspace, Membership


def personal_id(user_id):
    return str(uuid5(NAMESPACE_URL, 'agro:personal:' + user_id))


def ensure_personal(db, user):
    workspace_id = personal_id(user.id)
    if not db.get(Workspace, workspace_id):
        db.add(Workspace(id=workspace_id, name=user.name + ' — workspace', owner_id=user.id))
        db.flush()
        db.add(Membership(workspace_id=workspace_id, user_id=user.id, role='owner'))
        db.flush()
    return workspace_id


def set_context(db, user, requested=None):
    workspace_id = requested or personal_id(user.id)
    membership = db.get(Membership, (workspace_id, user.id))
    if not membership and user.role != 'ADM':
        raise HTTPException(404, 'Workspace not found')
    if not db.get(Workspace, workspace_id):
        raise HTTPException(404, 'Workspace not found')
    user.workspace_id = workspace_id
    user.workspace_role = membership.role if membership else 'platform_admin'


def require_editor(user):
    if user.role == 'ADM': return
    if getattr(user, 'workspace_role', None) not in ('owner', 'manager', 'editor'):
        raise HTTPException(403, 'Workspace is read-only for this member')
