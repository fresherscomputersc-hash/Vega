from pydantic import BaseModel, EmailStr
from typing import Literal, Optional
from datetime import datetime

class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    totp: str | None = None

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str
    organization_code: str = "VEGA-DEMO"
    role: str = "analyst"

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    organization_id: Optional[str] = None
    is_active: bool = True
    clearance: str = "INTERNAL"
    mfa_enabled: bool = False

class MfaEnrollRequest(BaseModel):
    # Re-authentication: a stolen token alone must not enrol a new authenticator.
    password: str

class MfaCodeRequest(BaseModel):
    code: str

class MfaStatus(BaseModel):
    mfa_enabled: bool
    enrolled: bool

class MfaEnrollment(BaseModel):
    secret: str
    otpauth_uri: str
    mfa_enabled: bool = False
    boundary: str = "The secret is shown once. Store it in the authenticator now; it is not returned again."

class OrgCreate(BaseModel):
    name: str
    code: str
    type: str = "unit"
    state: str = ""

class OrgOut(BaseModel):
    id: str
    name: str
    code: str
    type: str
    state: str
    is_active: bool

# A citation names a stored row. It is the only kind of reference a finding may make,
# because it is the only kind that can be resolved back to something a reviewer can look at.
CitationKind = Literal["observation", "track", "exercise"]

class CitationRef(BaseModel):
    kind: CitationKind
    id: str

class ReviewCreate(BaseModel):
    title: str
    description: str = ""
    classification: str = "INTERNAL"
    exercise_id: Optional[str] = None

class ReviewOut(BaseModel):
    id: str
    organization_id: str
    exercise_id: Optional[str] = None
    title: str
    description: str
    status: str
    classification: str
    created_by: str

class FindingCreate(BaseModel):
    title: str
    description: str = ""
    kind: str = "evidence"
    confidence: float = 0.5
    # Deliberately untyped: the router normalises both the citation form and a bare id, and
    # answers 400 with a readable message rather than pydantic's 422. Validation still runs
    # through CitationRef, so there is exactly one definition of a citation.
    evidence_refs: list = []

class FindingOut(BaseModel):
    id: str
    review_id: str
    title: str
    description: str
    kind: str
    confidence: float
    evidence_refs: list
    reviewer_status: str
    reviewed_by: str = ""
    reviewed_at: Optional[datetime] = None
