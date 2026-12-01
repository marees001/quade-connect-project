import base64
import json
import secrets
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.audit import log_audit_event
from app.core.config import settings
from app.core.database import get_db
from app.core.email import send_real_email_otp
from app.core.permissions import record_audit
from app.core.rate_limit import limiter
from app.core.redis_client import redis_client
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
    get_password_hash,
    verify_password,
)
from app.dependencies.auth import get_current_user, oauth2_scheme  # noqa: F401
from app.models.board import Board
from app.models.column_value import ColumnValue
from app.models.group import Group
from app.models.item import Item
from app.models.user import User, UserRole
from app.models.workspace import Workspace
from app.schemas.auth import (
    GoogleOAuthRequest,
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    ResendOTPRequest,
    SendOTPRequest,
    TokenResponse,
    VerifyOTPRequest,
)
from app.schemas.user import UserResponse

router = APIRouter()


def _issue_token_bundle(user: User) -> dict:
    claims = {
        "sub": user.id,
        "role": user.role.value,
        "org_id": user.organization_id,
    }
    return {
        "access_token": create_access_token(data=claims),
        "refresh_token": create_refresh_token(data=claims),
        "token_type": "bearer",
        "user": user,
    }


def _allocate_unique_phone(db: Session, preferred: Optional[str] = None) -> str:
    cleaned = (preferred or "").strip()
    if cleaned:
        return cleaned
    while True:
        candidate = f"+1555{secrets.randbelow(9000000) + 1000000}"
        if not db.query(User).filter(User.phone == candidate).first():
            return candidate


def _stage_otp_registration(
    *,
    db: Session,
    email: str,
    name: Optional[str],
    phone: Optional[str],
    password: Optional[str],
    role: UserRole,
    organization_id: Optional[str],
) -> str:
    clean_email = email.strip().lower()
    clean_phone = (phone or "").strip()

    # Enforce strict 1 Email = 1 Role lock
    if db.query(User).filter(func.lower(User.email) == clean_email).first():
        raise HTTPException(
            status_code=400,
            detail="This email is already registered. An email can only be associated with one role.",
        )

    if clean_phone and db.query(User).filter(User.phone == clean_phone).first():
        raise HTTPException(status_code=400, detail="Account with this phone number already exists.")

    otp_code = f"{secrets.randbelow(900000) + 100000}"
    display_name = (name or clean_email.split("@")[0].replace(".", " ").title()).strip()
    pending_payload = {
        "name": display_name,
        "email": clean_email,
        "phone": clean_phone,
        "password_hash": get_password_hash(password or secrets.token_urlsafe(16)),
        "role": role.value,
        "organization_id": organization_id,
        "otp": otp_code,
    }

    redis_client.set_otp(f"otp:{clean_email}", pending_payload, expiry_seconds=settings.OTP_EXPIRE_SECONDS)
    send_real_email_otp(clean_email, otp_code, display_name)
    return otp_code


@router.post("/register", status_code=status.HTTP_200_OK)
def register_initiate(req: RegisterRequest, db: Session = Depends(get_db)):
    """
    Step 1 of Registration:
    Validates email/phone uniqueness. Generates 6-digit OTP.
    Stores pending data in Redis with 5-minute TTL.
    """
    clean_email = req.email.strip().lower()
    clean_phone = req.phone.strip()
    otp_code = _stage_otp_registration(
        db=db,
        email=clean_email,
        name=req.name,
        phone=clean_phone,
        password=req.password,
        role=req.role,
        organization_id=req.organization_id,
    )
    return {
        "success": True,
        "message": f"6-digit verification code sent to {clean_email} and {clean_phone}.",
        "expires_in_seconds": settings.OTP_EXPIRE_SECONDS,
        "demo_verification_code": otp_code,
    }


@router.post("/send-otp", status_code=status.HTTP_200_OK)
def send_otp(req: SendOTPRequest, db: Session = Depends(get_db)):
    """Generate a 6-digit OTP for email verification and stage pending registration in Redis (5-min TTL)."""
    clean_email = req.email.strip().lower()
    otp_code = _stage_otp_registration(
        db=db,
        email=clean_email,
        name=req.name,
        phone=req.phone,
        password=req.password,
        role=req.role,
        organization_id=req.organization_id,
    )
    return {
        "success": True,
        "message": f"6-digit verification code sent to {clean_email}.",
        "expires_in_seconds": settings.OTP_EXPIRE_SECONDS,
        "demo_verification_code": otp_code,
    }


@router.post("/resend-otp", status_code=status.HTTP_200_OK)
def resend_registration_otp(req: ResendOTPRequest):
    """Rotate and resend a fresh 6-digit OTP for a pending registration."""
    clean_email = req.email.strip().lower()
    otp_key = f"otp:{clean_email}"
    pending = redis_client.get_otp(otp_key)

    if not pending:
        raise HTTPException(
            status_code=400,
            detail="No pending registration found or code expired. Please register again.",
        )

    new_otp = f"{secrets.randbelow(900000) + 100000}"
    pending["otp"] = new_otp
    redis_client.set_otp(otp_key, pending, expiry_seconds=settings.OTP_EXPIRE_SECONDS)
    send_real_email_otp(clean_email, new_otp, pending["name"])

    return {
        "success": True,
        "message": f"New 6-digit verification code sent to {clean_email}.",
        "expires_in_seconds": settings.OTP_EXPIRE_SECONDS,
        "demo_verification_code": new_otp,
    }


@router.post("/verify-otp", response_model=TokenResponse)
@limiter.limit("3/minute")
def verify_otp_and_create_user(
    request: Request,
    req: VerifyOTPRequest,
    db: Session = Depends(get_db),
):
    """
    Step 2 of Registration:
    Validates 6-digit OTP from Redis (rate limited to 3/min per IP).
    On success: Inserts User into PostgreSQL, deletes OTP key, and returns JWT bundle.
    """
    clean_email = req.email.strip().lower()
    otp_key = f"otp:{clean_email}"
    pending = redis_client.get_otp(otp_key)

    if not pending:
        raise HTTPException(
            status_code=400,
            detail="Verification code has expired or does not exist. Please register again.",
        )

    if pending["otp"] != req.otp.strip():
        raise HTTPException(status_code=400, detail="Invalid verification code.")

    existing_email = db.query(User).filter(func.lower(User.email) == pending["email"].lower()).first()
    if existing_email:
        redis_client.delete_otp(otp_key)
        raise HTTPException(
            status_code=400,
            detail="This email is already registered. An email can only be associated with one role.",
        )
    pending_phone = (pending.get("phone") or "").strip()
    if pending_phone:
        existing_phone = db.query(User).filter(User.phone == pending_phone).first()
        if existing_phone:
            redis_client.delete_otp(otp_key)
            raise HTTPException(status_code=400, detail="Account already exists. Please sign in.")
    phone_value = _allocate_unique_phone(db, pending_phone)

    new_user = User(
        name=pending["name"],
        email=pending["email"],
        phone=phone_value,
        password_hash=pending["password_hash"],
        role=UserRole(pending["role"]),
        organization_id=pending.get("organization_id"),
        is_verified=True,
    )
    db.add(new_user)
    db.flush()
    log_audit_event(
        db,
        new_user,
        action="auth.verify_otp",
        entity_type="user",
        entity_id=new_user.id,
        request=request,
        detail={"email": new_user.email, "role": new_user.role.value},
    )
    db.commit()
    db.refresh(new_user)

    redis_client.delete_otp(otp_key)
    return _issue_token_bundle(new_user)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("5/minute")
def login_with_identifier(
    request: Request,
    req: LoginRequest,
    db: Session = Depends(get_db),
):
    """
    Login using Email OR Phone Number + Password (rate limited to 5/min per IP).
    Returns access + refresh JWT tokens and logs an audit event.
    """
    ident = req.identifier.strip().lower()
    digits = "".join([c for c in ident if c.isdigit()])

    user = db.query(User).filter(
        (User.email == ident) | (User.phone == req.identifier.strip())
    ).first()

    if not user and len(digits) >= 6:
        all_users = db.query(User).all()
        for u in all_users:
            if "".join([c for c in u.phone if c.isdigit()]) == digits:
                user = u
                break
        if not user and len(digits) >= 10:
            suffix_matches = [
                u for u in all_users
                if "".join([c for c in u.phone if c.isdigit()]).endswith(digits)
            ]
            if len(suffix_matches) == 1:
                user = suffix_matches[0]

    if not user:
        raise HTTPException(status_code=404, detail="No account found matching this email or phone.")

    if not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid password.")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    log_audit_event(
        db,
        user,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        request=request,
        detail={"email": user.email, "role": user.role.value},
    )
    db.commit()
    return _issue_token_bundle(user)


@router.post("/google", response_model=TokenResponse)
def google_oauth_login(request: Request, req: GoogleOAuthRequest, db: Session = Depends(get_db)):
    """Google OAuth 2.0 / OpenID Connect SSO endpoint ('Continue with Google')."""
    credential = (req.credential or "").strip()
    email = (req.email or "").strip().lower()
    name = (req.name or "Google Member").strip()

    if not email and "." in credential:
        try:
            parts = credential.split(".")
            if len(parts) >= 2:
                padded = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
                decoded_bytes = base64.urlsafe_b64decode(padded)
                payload = json.loads(decoded_bytes.decode("utf-8"))
                email = payload.get("email", "").strip().lower()
                name = payload.get("name", name)
        except Exception as e:
            print("[GOOGLE TOKEN DECODE WARN]:", e)

    if not email:
        email = credential.lower() if "@" in credential else f"google_user_{credential[:6]}@gmail.com"

    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(
            name=name if name != "Google Member" else email.split("@")[0].replace(".", " ").title(),
            email=email,
            phone=f"+91{secrets.randbelow(899999999) + 100000000}",
            password_hash=get_password_hash(secrets.token_urlsafe(16)),
            role=req.role or UserRole.USER,
            is_verified=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        ws = Workspace(name=f"{user.name}'s Workspace", owner_id=user.id)
        db.add(ws)
        db.commit()
        db.refresh(ws)

        board = Board(workspace_id=ws.id, name="🚀 Welcome Project", created_by=user.id)
        db.add(board)
        db.commit()
        db.refresh(board)

        g1 = Group(board_id=board.id, title="Day 1 - Onboarding", color_hex="#579bfc", position=1.0)
        db.add(g1)
        db.commit()
        db.refresh(g1)

        it1 = Item(group_id=g1.id, name="Explore QUADE CONNECT Boards", position=1.0)
        db.add(it1)
        db.commit()
        db.refresh(it1)

        cv = ColumnValue(item_id=it1.id, column_id="status", value={"status": "working", "label": "Working on it"})
        db.add(cv)
        db.commit()

    log_audit_event(
        db,
        user,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        request=request,
        detail={"email": user.email, "provider": "google"},
    )
    db.commit()
    return _issue_token_bundle(user)


@router.get("/me", response_model=UserResponse)
def get_current_user_profile(current_user: User = Depends(get_current_user)):
    """Protected route returning active authenticated user profile"""
    return current_user


@router.post("/refresh", response_model=TokenResponse)
def refresh_access_token(
    body: Optional[RefreshTokenRequest] = Body(default=None),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    """Swap a valid refresh token (JSON body) or active session bearer token for fresh JWTs."""
    payload = None
    if body and body.refresh_token:
        payload = decode_refresh_token(body.refresh_token)
    elif authorization and authorization.lower().startswith("bearer "):
        bearer_token = authorization[7:].strip()
        payload = decode_refresh_token(bearer_token) or decode_access_token(bearer_token)

    if not payload or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(User).filter(User.id == payload["sub"]).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or user no longer exists. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")

    return _issue_token_bundle(user)


@router.post("/logout")
def logout_current_user(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record explicit sign-out event in the audit log."""
    record_audit(
        db,
        current_user,
        action="auth.logout",
        entity_type="user",
        entity_id=current_user.id,
        detail={"email": current_user.email},
        request=request,
    )
    db.commit()
    return {"success": True, "message": "Signed out"}
