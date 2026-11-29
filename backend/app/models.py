"""VEGA — SQLAlchemy models. Postgres-ready; SQLite for local dev.

Eight tables, and every one of them appears in an exercise review or the report compiled
from it:

    organizations  the tenant
    users          who may review, and at what clearance
    audit_events   the hash-chained record of who did what
    exercises      a recorded airspace exercise
    tracks         a moving object within an exercise
    observations   one timestamped position report
    reviews        a review opened against an exercise
    findings       a statement in that review, citing stored observations

Plus ``revoked_tokens``, the denylist that makes logout take effect before a JWT expires.

There is no entity register, no document store and no connector table, because the product
does not do those things.
"""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, Integer, Float, Boolean, DateTime, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import relationship
from .db import Base

def uid():
    return str(uuid.uuid4())

def now():
    return datetime.now(timezone.utc)

class Organization(Base):
    __tablename__ = "organizations"
    id = Column(String, primary_key=True, default=uid)
    name = Column(String, nullable=False)
    code = Column(String, unique=True, nullable=False)
    type = Column(String, default="unit")  # unit, command, agency
    state = Column(String, default="")
    classification = Column(String, default="INTERNAL")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=now)
    users = relationship("User", back_populates="organization")

class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=uid)
    email = Column(String, unique=True, nullable=False, index=True)
    full_name = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="analyst")  # platform_admin, org_admin, analyst, reviewer, readonly, auditor
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=True)
    is_active = Column(Boolean, default=True)
    mfa_enabled = Column(Boolean, default=False)
    mfa_secret = Column(String, nullable=True)
    clearance = Column(String, default="INTERNAL")  # INTERNAL < RESTRICTED < PROTECTED
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=now)
    organization = relationship("Organization", back_populates="users")


class RevokedToken(Base):
    """A JWT denied before its natural expiry (PS-1 §12, KI-05).

    Keyed by the token's ``jti``. Logout and MFA changes write here; ``get_current_user``
    refuses a token whose ``jti`` is present. Expired rows are pruned opportunistically so
    the table stays small.
    """
    __tablename__ = "revoked_tokens"
    id = Column(String, primary_key=True)                     # the token's jti
    user_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    expires_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, default=now)
    reason = Column(String, default="")


class Exercise(Base):
    """A recorded airspace exercise: a fixed set of timestamped track observations.

    This is an *exercise record*, not a live feed. Every observation is a stored row with a
    timestamp; replay reconstructs state at a chosen instant from those rows alone.
    """
    __tablename__ = "exercises"
    id = Column(String, primary_key=True, default=uid)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    code = Column(String, default="", index=True)          # stable exercise code, e.g. EX-ALPHA
    name = Column(String, nullable=False)
    description = Column(Text, default="")
    classification = Column(String, default="INTERNAL")
    status = Column(String, default="ready")               # ready, archived
    exercise_at = Column(DateTime, nullable=True)          # nominal exercise start
    source_file = Column(String, default="")
    is_synthetic = Column(Boolean, default=True)
    stale_after_s = Column(Integer, default=30)            # staleness threshold for replay display
    provenance = Column(JSON, default=dict)
    created_by = Column(String, default="")
    created_at = Column(DateTime, default=now, index=True)

class Track(Base):
    """One moving object within an exercise (a 'track' in exercise terms)."""
    __tablename__ = "tracks"
    id = Column(String, primary_key=True, default=uid)
    exercise_id = Column(String, ForeignKey("exercises.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    track_ref = Column(String, nullable=False, index=True)   # identifier as supplied in the record
    label = Column(String, default="")                       # analyst-facing label
    platform_class = Column(String, default="unknown")       # supplied classification (training label)
    label_source = Column(String, default="provided")        # provided | analyst | unknown
    attributes = Column(JSON, default=dict)
    created_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("exercise_id", "track_ref", name="uq_track_exercise_ref"),)

class Classification(Base):
    """The current automated threat assessment for one track (PS-1 §6.1).

    Stored separately from Track's supplied label so an inferred class can never be
    mistaken for input data. ``evidence_observation_ids`` and ``ranking`` make the
    assessment explainable; ``method`` records the scorer version so results are
    reproducible and comparable across runs.
    """
    __tablename__ = "classifications"
    id = Column(String, primary_key=True, default=uid)
    track_id = Column(String, ForeignKey("tracks.id"), nullable=False, index=True)
    exercise_id = Column(String, ForeignKey("exercises.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    predicted_class = Column(String, default="unknown")
    confidence = Column(Float, default=0.0)
    margin = Column(Float, default=0.0)
    ranking = Column(JSON, default=list)
    features = Column(JSON, default=dict)
    method = Column(String, default="rule_signature_v1")
    evidence_observation_ids = Column(JSON, default=list)
    supplied_class = Column(String, default="")
    classified_by = Column(String, default="")
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)
    __table_args__ = (UniqueConstraint("track_id", name="uq_classification_track"),)


class ADAsset(Base):
    """An air-defence asset available for response planning (PS-1 §11).

    A defensive resource with a position, engagement radius and altitude band. Assets
    belong to an exercise so training scenarios can have their own order of battle.
    No weapon guidance or automated engagement is implied: this is a planning input.
    """
    __tablename__ = "ad_assets"
    id = Column(String, primary_key=True, default=uid)
    exercise_id = Column(String, ForeignKey("exercises.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    ref = Column(String, nullable=False, index=True)            # e.g. SAM-1
    name = Column(String, default="")
    asset_type = Column(String, default="sam")                  # sam, aaa, interceptor, jammer, sensor
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    engagement_radius_m = Column(Float, default=50000)
    min_altitude_m = Column(Float, default=0)
    max_altitude_m = Column(Float, default=30000)
    readiness = Column(String, default="ready")                 # ready, degraded, unavailable
    is_synthetic = Column(Boolean, default=True)
    created_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("exercise_id", "ref", name="uq_ad_asset_exercise_ref"),)


class Observation(Base):
    """A single timestamped position report for a track, as recorded in the exercise file."""
    __tablename__ = "observations"
    id = Column(String, primary_key=True, default=uid)
    exercise_id = Column(String, ForeignKey("exercises.id"), nullable=False, index=True)
    track_id = Column(String, ForeignKey("tracks.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    observed_at = Column(DateTime, nullable=False, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    altitude_m = Column(Float, nullable=True)
    speed_mps = Column(Float, nullable=True)
    heading_deg = Column(Float, nullable=True)
    sensor = Column(String, default="unknown")             # radar | eo_ir | passive_rf | manual | unknown
    confidence = Column(Float, default=1.0)
    is_synthetic = Column(Boolean, default=True)
    raw = Column(JSON, default=dict)

class Review(Base):
    """A review opened against an exercise. Findings hang off it; the report is compiled from it."""
    __tablename__ = "reviews"
    id = Column(String, primary_key=True, default=uid)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    exercise_id = Column(String, ForeignKey("exercises.id"), nullable=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, default="")
    status = Column(String, default="open")  # open, in_review, closed
    classification = Column(String, default="INTERNAL")
    created_by = Column(String, default="")
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)

class Finding(Base):
    """A statement in a review.

    `evidence_refs` holds citations to stored rows. A finding of kind `evidence` or
    `conclusion` must cite at least one, so every statement in a report resolves to a row.
    """
    __tablename__ = "findings"
    id = Column(String, primary_key=True, default=uid)
    review_id = Column(String, ForeignKey("reviews.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("organizations.id"), nullable=False, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, default="")
    kind = Column(String, default="evidence")  # evidence, assumption, hypothesis, conclusion
    confidence = Column(Float, default=0.5)
    evidence_refs = Column(JSON, default=list)
    reviewer_status = Column(String, default="pending")  # pending, approved, rejected, needs_revision
    reviewed_by = Column(String, default="")
    reviewed_at = Column(DateTime, nullable=True)
    created_by = Column(String, default="")
    created_at = Column(DateTime, default=now)

class AuditEvent(Base):
    __tablename__ = "audit_events"
    id = Column(String, primary_key=True, default=uid)
    organization_id = Column(String, nullable=True, index=True)
    user_id = Column(String, nullable=True)
    action = Column(String, nullable=False, index=True)
    resource = Column(String, default="")
    detail = Column(Text, default="")
    ip_address = Column(String, default="")
    purpose = Column(String, default="")
    seq = Column(Integer, default=0, index=True)   # monotonic ordering for chain verification
    prev_hash = Column(String, default="")
    row_hash = Column(String, default="", index=True)
    created_at = Column(DateTime, default=now, index=True)
