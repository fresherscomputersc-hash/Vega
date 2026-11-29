from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import RevokedToken, User, Organization
from ..schemas import (LoginRequest, RegisterRequest, TokenResponse, UserOut,
                       MfaEnrollRequest, MfaCodeRequest, MfaStatus, MfaEnrollment)
from ..security import hash_password, verify_password, create_access_token, decode_token
from ..deps import get_current_user, audit
from ..auth_limits import is_throttled, record_failure, clear as clear_throttle
from datetime import datetime, timezone
import pyotp

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

MFA_ISSUER = "VEGA"


def _now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _prune_revoked(db: Session) -> None:
    db.query(RevokedToken).filter(RevokedToken.expires_at < _now_naive()).delete(
        synchronize_session=False
    )


def _revoke(db: Session, token: str, user: User, reason: str) -> bool:
    """Deny a token before its expiry. Returns True if it was revoked."""
    try:
        payload = decode_token(token)
    except Exception:
        return False
    jti = payload.get("jti")
    if not jti:
        return False
    if db.query(RevokedToken.id).filter(RevokedToken.id == jti).first() is None:
        exp = payload.get("exp")
        db.add(RevokedToken(
            id=jti,
            user_id=user.id,
            expires_at=datetime.fromtimestamp(exp, timezone.utc).replace(tzinfo=None)
            if exp else None,
            revoked_at=_now_naive(),
            reason=reason[:200],
        ))
    _prune_revoked(db)
    db.commit()
    return True


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header.lower().startswith("bearer ") else ""


@router.post("/register", response_model=TokenResponse)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    org = db.query(Organization).filter(Organization.code == payload.organization_code).first()
    if not org:
        raise HTTPException(status_code=400, detail="Organization not found")
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(email=payload.email, full_name=payload.full_name,
                hashed_password=hash_password(payload.password),
                role=payload.role, organization_id=org.id)
    db.add(user); db.commit(); db.refresh(user)
    audit(db, user, "auth.register", user.id, f"Registered {payload.email}", org.id, request.client.host if request.client else "")
    token = create_access_token(user.id, {"org": org.id, "role": user.role})
    return {"access_token": token, "token_type": "bearer"}

@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    key = request.client.host if request.client else "unknown"
    if is_throttled(key):
        raise HTTPException(status_code=429, detail="Too many failed sign-in attempts. Retry in one minute.")
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        record_failure(key)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account inactive")
    if user.mfa_enabled:
        if not payload.totp:
            raise HTTPException(status_code=401,
                                detail="MFA required: resubmit with the current 6-digit authenticator code")
        if not pyotp.TOTP(user.mfa_secret or "").verify(payload.totp, valid_window=1):
            record_failure(key)
            audit(db, user, "auth.mfa_failed", user.id, "invalid TOTP at login",
                  user.organization_id, request.client.host if request.client else "")
            raise HTTPException(status_code=401, detail="Invalid authenticator code")
    clear_throttle(key)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, user, "auth.login", user.id, f"Login {payload.email}", user.organization_id, request.client.host if request.client else "")
    token = create_access_token(user.id, {"org": user.organization_id, "role": user.role})
    return {"access_token": token, "token_type": "bearer"}

@router.get("/me", response_model=UserOut)
def me(current: User = Depends(get_current_user)):
    return current

@router.get("/mfa", response_model=MfaStatus)
def mfa_status(current: User = Depends(get_current_user)):
    """Whether MFA is active, and whether an unconfirmed secret is already staged."""
    return {"mfa_enabled": bool(current.mfa_enabled),
            "enrolled": bool(current.mfa_secret)}

@router.post("/mfa/enroll", response_model=MfaEnrollment)
def mfa_enroll(payload: MfaEnrollRequest, request: Request,
               current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Stage a new TOTP secret. Requires the account password; MFA is not active yet."""
    if not verify_password(payload.password, current.hashed_password):
        record_failure(request.client.host if request.client else "unknown")
        raise HTTPException(status_code=401, detail="Password is incorrect")
    secret = pyotp.random_base32()
    current.mfa_secret = secret
    current.mfa_enabled = False
    db.commit()
    audit(db, current, "auth.mfa_enroll", current.id, "TOTP secret staged",
          current.organization_id, request.client.host if request.client else "")
    uri = pyotp.TOTP(secret).provisioning_uri(name=current.email, issuer_name=MFA_ISSUER)
    return {"secret": secret, "otpauth_uri": uri, "mfa_enabled": False}

@router.post("/mfa/activate", response_model=MfaStatus)
def mfa_activate(payload: MfaCodeRequest, request: Request,
                 current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Confirm the staged secret with a live code and turn MFA on."""
    if not current.mfa_secret:
        raise HTTPException(status_code=400, detail="No MFA secret staged; enroll first")
    if not pyotp.TOTP(current.mfa_secret).verify(payload.code.strip(), valid_window=1):
        audit(db, current, "auth.mfa_failed", current.id, "invalid TOTP at activation",
              current.organization_id, request.client.host if request.client else "")
        raise HTTPException(status_code=400, detail="Invalid authenticator code")
    current.mfa_enabled = True
    db.commit()
    audit(db, current, "auth.mfa_enabled", current.id, "MFA activated",
          current.organization_id, request.client.host if request.client else "")
    return {"mfa_enabled": True, "enrolled": True}

@router.post("/mfa/disable", response_model=MfaStatus)
def mfa_disable(payload: MfaCodeRequest, request: Request,
                current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Turn MFA off. Requires a current code, so a stolen token cannot remove the factor."""
    if not current.mfa_enabled or not current.mfa_secret:
        raise HTTPException(status_code=400, detail="MFA is not enabled")
    if not pyotp.TOTP(current.mfa_secret).verify(payload.code.strip(), valid_window=1):
        audit(db, current, "auth.mfa_failed", current.id, "invalid TOTP at disable",
              current.organization_id, request.client.host if request.client else "")
        raise HTTPException(status_code=400, detail="Invalid authenticator code")
    current.mfa_enabled = False
    current.mfa_secret = None
    db.commit()
    audit(db, current, "auth.mfa_disabled", current.id, "MFA disabled",
          current.organization_id, request.client.host if request.client else "")
    return {"mfa_enabled": False, "enrolled": False}

@router.post("/logout")
def logout(request: Request, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Revoke the presented token so it cannot be replayed before its expiry."""
    revoked = _revoke(db, _bearer(request), current, "logout")
    audit(db, current, "auth.logout", current.id,
          "Logout; token revoked" if revoked else "Logout",
          current.organization_id, request.client.host if request.client else "")
    return {"status": "logged out", "token_revoked": revoked}
