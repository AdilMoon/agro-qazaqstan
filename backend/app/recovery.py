"""Password recovery with single-use hashed tokens and session revocation."""
import secrets
from datetime import timedelta
from pydantic import BaseModel, EmailStr, Field, field_validator
from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy import select, delete
from .auth import rate_limit, digest, hash_password, send_account_email
from .db import get_db, now
from .models import User, PasswordReset, Session
from .schemas import Register
from .services import audit
from .config import ORIGIN

router=APIRouter(prefix='/api/auth',tags=['Authentication'])

class ForgotPassword(BaseModel):
    email: EmailStr

class ResetPassword(BaseModel):
    token: str = Field(min_length=20,max_length=200)
    password: str = Field(min_length=12,max_length=72)
    @field_validator('password')
    @classmethod
    def strong(cls,value): return Register.strong_password(value)

@router.post('/forgot-password',status_code=202)
def forgot_password(body:ForgotPassword,request:Request,db=Depends(get_db)):
    email=body.email.lower()
    rate_limit('reset-ip:'+request.client.host,5,300)
    rate_limit('reset-email:'+digest(email),3,900)
    response={'message':'If this address has a verified active account, recovery instructions will be sent.'}
    user=db.scalar(select(User).where(User.email==email,User.active.is_(True),User.verified.is_(True)).with_for_update())
    if not user: return response
    token=secrets.token_urlsafe(40)
    db.execute(delete(PasswordReset).where(PasswordReset.user_id==user.id))
    db.add(PasswordReset(token_hash=digest(token),user_id=user.id,expires_at=now()+timedelta(minutes=15)))
    # Save token first. Failure cannot resurrect a previously invalidated token.
    audit(db,user,'auth.recovery_requested',user.code);db.commit()
    try:
        send_account_email(user,'Password recovery',
            f'Reset your password within 15 minutes:\n{ORIGIN}/?reset={token}\nIf you did not request this, ignore this message.',
            suffix='reset')
    except Exception:
        # Same public response to avoid exposing which accounts exist.
        import logging
        logging.getLogger('agro').exception('Recovery email delivery failed')
    return response

@router.post('/reset-password')
def reset_password(body:ResetPassword,request:Request,db=Depends(get_db)):
    rate_limit('reset-consume:'+request.client.host,10,300)
    token_hash=digest(body.token)
    candidate=db.get(PasswordReset,token_hash)
    if not candidate or candidate.expires_at<now(): raise HTTPException(400,'Invalid or expired recovery token')
    user=db.scalar(select(User).where(User.id==candidate.user_id).with_for_update())
    if not user or not user.active or not user.verified: raise HTTPException(400,'Invalid or expired recovery token')
    consumed=db.execute(delete(PasswordReset).where(PasswordReset.token_hash==token_hash,PasswordReset.expires_at>=now()).returning(PasswordReset.user_id)).scalar_one_or_none()
    if not consumed: raise HTTPException(400,'Invalid or expired recovery token')
    user.password_hash=hash_password(body.password)
    db.execute(delete(PasswordReset).where(PasswordReset.user_id==user.id))
    db.execute(delete(Session).where(Session.user_id==user.id))
    audit(db,user,'auth.password_recovered',user.code);db.commit()
    return {'message':'Password changed. Sign in again on all devices.'}
