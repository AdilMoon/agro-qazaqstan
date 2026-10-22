"""Account removal preserves business history without retaining login credentials."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, delete, update
from .auth import roles, rate_limit
from .db import get_db, now
from .models import User, Session, Verification, PasswordReset, Workspace, Membership, AnalysisResult, JobOutbox
from .agronomy_models import FieldWork
from .monitor_models import MonitorCase
from .services import audit
from .tenancy import personal_id

router=APIRouter(prefix='/api/users',tags=['Administration'])


class DeleteAccount(BaseModel):
    confirmation_code: str=Field(min_length=1,max_length=50)
    reason: Literal['abusive_profile','spam','duplicate','other']


@router.delete('/{user_id}')
def delete_account(user_id:str,body:DeleteAccount,actor=Depends(roles('ADM')),db=Depends(get_db)):
    rate_limit('user-delete:'+actor.id,30,3600)
    if user_id==actor.id: raise HTTPException(400,'You cannot delete your own account')
    target=db.scalar(select(User).where(User.id==user_id).with_for_update())
    if not target: raise HTTPException(404,'User not found')
    if body.confirmation_code!=target.code: raise HTTPException(409,'Confirmation code does not match')
    if target.deleted_at is not None: return {'deleted':True,'id':target.id,'code':target.code}
    if target.role=='ADM': raise HTTPException(409,'Change the administrator role before deleting this account')

    # Keep references from reports, seasons and audit history intact.
    target.deleted_at=now(); target.active=False; target.verified=False
    target.email_verification_required=True; target.role='GST'
    target.name='Deleted user / Жойылған пайдаланушы / Удалённый пользователь'
    target.email='deleted-'+target.id+'@users.invalid'
    target.password_hash='!deleted'
    for model in (Session,Verification,PasswordReset,Membership):
        db.execute(delete(model).where(model.user_id==target.id))
    # Existing team members keep access; the deleting admin can manage orphaned data.
    for workspace in db.scalars(select(Workspace).where(Workspace.owner_id==target.id)):
        if workspace.id==personal_id(target.id): workspace.name='Archive · '+target.code
        member=db.get(Membership,(workspace.id,actor.id))
        if member: member.role='owner'
        else: db.add(Membership(workspace_id=workspace.id,user_id=actor.id,role='owner'))
    db.execute(update(FieldWork).where(FieldWork.assignee_id==target.id).values(
        assignee_id=None,revision=FieldWork.revision+1,updated_at=now()))
    db.execute(update(MonitorCase).where(MonitorCase.assignee_id==target.id).values(
        assignee_id=None,revision=MonitorCase.revision+1,updated_at=now()))
    pending=list(db.scalars(select(AnalysisResult.id).where(AnalysisResult.owner_id==target.id,
        AnalysisResult.status.in_(['queued','running']))))
    if pending:
        db.execute(update(AnalysisResult).where(AnalysisResult.id.in_(pending),
            AnalysisResult.status.in_(['queued','running'])).values(status='cancelled',completed_at=now()))
        db.execute(delete(JobOutbox).where(JobOutbox.job_id.in_(pending)))
    audit(db,actor,'user.deleted',target.code,reason=body.reason,target_id=target.id)
    db.commit()
    return {'deleted':True,'id':target.id,'code':target.code}
