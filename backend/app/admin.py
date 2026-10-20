"""Interactive administrator bootstrap."""
import argparse
import getpass
from sqlalchemy import select
from .db import SessionLocal
from .migrate import migrate
from .models import User
from .auth import hash_password
from .schemas import Register
from .services import code,audit

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--email',required=True); parser.add_argument('--name',required=True)
    args=parser.parse_args()
    password=getpass.getpass('Password (12+ characters): ')
    if password!=getpass.getpass('Confirm password: '): raise SystemExit('Passwords differ')
    valid=Register(email=args.email,name=args.name,password=password)
    migrate()
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email==valid.email.lower())): raise SystemExit('Account already exists')
        user=User(code=code(db,'USR-ADM'),email=valid.email.lower(),name=valid.name,password_hash=hash_password(password),role='ADM',verified=True)
        db.add(user);db.flush();audit(db,user,'admin.bootstrap',user.code);db.commit()
        print('Administrator created:',user.code)
if __name__=='__main__': main()
