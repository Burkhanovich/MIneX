"""
backend/app/api/auth.py — Login endpoint that issues JWT access tokens.

security.py already implements create_access_token()/RBAC, but nothing in the
API issued a token — meaning every protected endpoint (dashboard, gps,
vehicles, weighbridge) was unreachable from the frontend, which never had a
token to send. This closes that gap by checking credentials against the
`users` table (seeded with demo accounts by app/core/seed.py).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..core.security import create_access_token, verify_password
from ..models.database import User

router = APIRouter()


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    full_name: str


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .filter(User.username == body.username, User.is_active.is_(True))
        .first()
    )
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Login yoki parol noto'g'ri",
        )
    token = create_access_token({
        "user_id": user.id,
        "username": user.username,
        "role": user.role,
    })
    return LoginResponse(access_token=token, role=user.role, full_name=user.full_name or user.username)
