"""Workspace and session management endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from pydantic import BaseModel, Field, EmailStr
from typing import Literal
from sqlalchemy import select, delete
from .db import get_db, now
from .auth import current_user, user_json
from .models import Workspace, Membership, User, Session
from .services import audit
from .tenancy import personal_id

router = APIRouter(prefix='/api', tags=['Workspaces'])

class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)

class MemberCreate(BaseModel):
    email: EmailStr
    role: Literal['manager', 'editor', 'viewer'] = 'viewer'

class MemberUpdate(BaseModel):
    role: Literal['manager', 'editor', 'viewer']

def workspace_access(db, workspace_id, user, manage=False):
    workspace = db.get(Workspace, workspace_id)
    member = db.get(Membership, (workspace_id, user.id))
    if not workspace or (not member and user.role != 'ADM'):
        raise HTTPException(404, 'Workspace not found')
    if manage and user.role != 'ADM' and member.role not in ('owner', 'manager'):
        raise HTTPException(403, 'Workspace manager required')
    return workspace

@router.get('/workspaces')
def list_workspaces(user=Depends(current_user), db=Depends(get_db)):
    rows = db.execute(select(Workspace, Membership.role).join(Membership).where(Membership.user_id == user.id).order_by(Workspace.created_at))
    return [dict(id=w.id, name=w.name, role=role, personal=w.id == personal_id(user.id)) for w, role in rows]

@router.post('/workspaces', status_code=201)
def create_workspace(body: WorkspaceCreate, user=Depends(current_user), db=Depends(get_db)):
    if user.role == 'GST': raise HTTPException(403, 'Guest cannot create workspaces')
    from .auth import rate_limit
    rate_limit('workspace:' + user.id, 10, 3600)
    workspace = Workspace(name=body.name, owner_id=user.id)
    db.add(workspace); db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=user.id, role='owner'))
    audit(db, user, 'workspace.created', workspace.id); db.commit()
    return dict(id=workspace.id, name=workspace.name, role='owner')


@router.post('/workspaces/example')
def example_workspace(user=Depends(current_user), db=Depends(get_db)):
    if user.role == 'GST': raise HTTPException(403, 'Guest cannot create workspaces')
    from .auth import rate_limit
    from .sample_data import ensure_example_farm
    rate_limit('example-farm:'+user.id, 10, 3600)
    result = ensure_example_farm(db, user)
    db.commit()
    return result

@router.get('/workspaces/{workspace_id}/members')
def members(workspace_id: str, user=Depends(current_user), db=Depends(get_db),
            offset: int=Query(0, ge=0), limit: int=Query(100, ge=1, le=200)):
    workspace_access(db, workspace_id, user, True)
    rows = db.execute(select(User, Membership.role).join(Membership).where(Membership.workspace_id == workspace_id).order_by(User.id).offset(offset).limit(limit))
    return [dict(user_id=u.id, name=u.name, email=u.email, role=role) for u, role in rows]

@router.post('/workspaces/{workspace_id}/members', status_code=201)
def add_member(workspace_id: str, body: MemberCreate, user=Depends(current_user), db=Depends(get_db)):
    workspace = workspace_access(db, workspace_id, user, True)
    if workspace.id == personal_id(workspace.owner_id):
        raise HTTPException(409, 'Personal workspaces cannot have additional members; create a team workspace')
    target = db.scalar(select(User).where(User.email == body.email.lower(), User.active.is_(True), User.verified.is_(True)))
    if not target: raise HTTPException(404, 'Verified user not found')
    if db.get(Membership, (workspace_id, target.id)): raise HTTPException(409, 'Already a member')
    db.add(Membership(workspace_id=workspace_id, user_id=target.id, role=body.role))
    audit(db, user, 'workspace.member_added', workspace_id, user_id=target.id, role=body.role); db.commit()
    return {'user_id': target.id, 'role': body.role}

def editable_member(db, workspace_id, user_id, user):
    workspace_access(db, workspace_id, user, True)
    target = db.get(Membership, (workspace_id, user_id))
    if not target: raise HTTPException(404, 'Member not found')
    if target.role == 'owner': raise HTTPException(409, 'Workspace owner cannot be removed or demoted')
    return target

@router.patch('/workspaces/{workspace_id}/members/{user_id}')
def change_member(workspace_id: str, user_id: str, body: MemberUpdate, user=Depends(current_user), db=Depends(get_db)):
    target = editable_member(db, workspace_id, user_id, user)
    target.role = body.role
    audit(db, user, 'workspace.member_updated', workspace_id, user_id=user_id, role=body.role); db.commit()
    return {'ok': True}

@router.delete('/workspaces/{workspace_id}/members/{user_id}')
def remove_member(workspace_id: str, user_id: str, user=Depends(current_user), db=Depends(get_db)):
    target = editable_member(db, workspace_id, user_id, user)
    db.delete(target)
    audit(db, user, 'workspace.member_removed', workspace_id, user_id=user_id); db.commit()
    return {'ok': True}

@router.get('/auth/sessions', tags=['Authentication'])
def sessions(request: Request, user=Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(Session).where(Session.user_id == user.id, Session.expires_at > now()).order_by(Session.expires_at.desc()).limit(100))
    return [dict(id=s.token_hash, expires_at=s.expires_at.isoformat(), current=s.token_hash == request.state.session.token_hash) for s in rows]

@router.delete('/auth/sessions/{session_id}', tags=['Authentication'])
def revoke_session(session_id: str, response: Response, request: Request, user=Depends(current_user), db=Depends(get_db)):
    target = db.get(Session, session_id)
    if not target or target.user_id != user.id: raise HTTPException(404, 'Session not found')
    db.delete(target); audit(db, user, 'auth.session_revoked'); db.commit()
    if session_id == request.state.session.token_hash: response.delete_cookie('agro_session', path='/')
    return {'ok': True}
