"""Idempotent synthetic demonstration data — VEGA airspace exercise review.

EVERY record created here is synthetic and labelled as such. No real exercise recording,
classified data or operational information is present.

What this seeds, and why each piece exists:

    two tenants        so tenant isolation is demonstrable with real data
    four users         analyst / reviewer / admin, plus a second-tenant analyst
    one exercise       EX-ALPHA: three tracks, one internal gap, one silent tail,
                       one unlabelled contact
    one review         with two findings, one cited and one assumption, so the report
                       and the reviewer queue are not empty on a fresh install
"""
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from .models import Organization, User, Exercise, Track, Observation, Review, Finding, ADAsset
from .security import hash_password

SYNTH = "SYNTHETIC-EXERCISE-DEMO"

CLEARANCE_BY_ROLE = {"platform_admin": "PROTECTED", "org_admin": "RESTRICTED",
                     "auditor": "RESTRICTED"}


def _user(db, email, name, role, org, pw):
    u = db.query(User).filter(User.email == email).first()
    if u:
        return u
    u = User(email=email, full_name=name, role=role, organization_id=org.id,
             clearance=CLEARANCE_BY_ROLE.get(role, "INTERNAL"),
             hashed_password=hash_password(pw))
    db.add(u); db.flush()
    return u


def seed(db: Session):
    if db.query(Organization).filter(Organization.code == "VEGA-DEMO").first():
        return {"status": "already_seeded"}

    north = Organization(name="Northern Sector Airspace Cell (Synthetic)",
                         code="VEGA-DEMO", type="unit", state="Northern Sector",
                         classification="INTERNAL")
    coast = Organization(name="Coastal Approach Review Unit (Synthetic)",
                         code="VEGA-COASTAL", type="unit", state="Eastern Sector",
                         classification="INTERNAL")
    db.add_all([north, coast]); db.flush()

    _user(db, "admin@gotham-demo.in", "Review Administrator", "platform_admin", north, "Gotham@2026")
    _user(db, "analyst@gotham-demo.in", "Exercise Analyst", "analyst", north, "Gotham@2026")
    _user(db, "reviewer@gotham-demo.in", "Reviewing Officer", "reviewer", north, "Gotham@2026")
    _user(db, "disaster@gotham-demo.in", "Coastal Analyst (Second Tenant)", "analyst", coast, "Gotham@2026")

    # Defence call-sign aliases, kept so existing logins continue to work.
    _user(db, "admin@vega-defence.in", "Review Administrator", "platform_admin", north, "Gotham@2026")
    _user(db, "intel@vega-defence.in", "Exercise Analyst", "analyst", north, "Gotham@2026")
    _user(db, "reviewer@vega-defence.in", "Reviewing Officer", "reviewer", north, "Gotham@2026")
    _user(db, "maritime@vega-defence.in", "Coastal Analyst (Second Tenant)", "analyst", coast, "Gotham@2026")

    exercise = _seed_exercise(db, north.id)
    _seed_assets(db, north.id, exercise)
    _seed_review(db, north.id, exercise)

    db.commit()
    return {"status": "seeded", "organizations": 2, "exercises": 1, "reviews": 1}


def _seed_exercise(db: Session, org_id: str) -> Exercise:
    """One synthetic airspace exercise: 3 tracks, one recorded gap, one unlabelled track."""
    existing = db.query(Exercise).filter(Exercise.code == "EX-ALPHA").first()
    if existing:
        return existing

    base = datetime(2026, 3, 14, 9, 0, tzinfo=timezone.utc)
    exercise = Exercise(
        organization_id=org_id, code="EX-ALPHA",
        name="Exercise ALPHA — Coastal Approach Replay (Synthetic)",
        description=("Recorded synthetic exercise. Three tracks observed on a coastal approach. "
                     "One track stops reporting mid-exercise, one misses fixes in the middle of its "
                     "track, and one carries no supplied label, so the replay shows incomplete data "
                     "rather than a clean picture."),
        classification="INTERNAL", status="ready", exercise_at=base,
        source_file="exercise_alpha_synthetic.csv", is_synthetic=True, stale_after_s=45,
        created_by="analyst@gotham-demo.in",
        provenance={"source": SYNTH, "label": "SYNTHETIC EXERCISE DATA",
                    "note": "Supplied labels are training annotations, not automated classifications."},
    )
    db.add(exercise); db.flush()

    # track_ref, label, supplied class, first offset (s), step (s), fixes, path, skip indices
    specs = [
        ("TRK-A", "Coastal inbound 1", "fixed_wing", 0, 30, 12, (20.05, 86.10, -0.012, -0.030), None),
        # TRK-B stops reporting after its 5th fix, so the tail of the recording is silent.
        ("TRK-B", "Coastal inbound 2", "rotary", 60, 30, 5, (20.35, 86.40, -0.010, -0.025), None),
        # TRK-C misses fixes 2 and 3, which is an internal gap in the middle of its track.
        ("TRK-C", "Unlabelled contact", "unknown", 90, 45, 8, (19.85, 85.70, 0.008, 0.020), (2, 3)),
    ]
    for ref, label, klass, first, step, count, (lat0, lon0, dlat, dlon), skip in specs:
        track = Track(exercise_id=exercise.id, organization_id=org_id, track_ref=ref,
                      label=label, platform_class=klass,
                      label_source="provided" if klass != "unknown" else "unknown")
        db.add(track); db.flush()
        for i in range(count):
            if skip and i in skip:
                continue  # a recorded gap, not an interpolated position
            db.add(Observation(
                exercise_id=exercise.id, track_id=track.id, organization_id=org_id,
                observed_at=base + timedelta(seconds=first + i * step),
                latitude=round(lat0 + dlat * i, 5), longitude=round(lon0 + dlon * i, 5),
                altitude_m=900 + i * 40, speed_mps=210 - i * 3, heading_deg=205,
                sensor="radar" if i % 3 else "eo_ir",
                confidence=0.95 if i % 4 else 0.72, is_synthetic=True,
                raw={"seeded": True},
            ))
    db.flush()
    return exercise


def _seed_assets(db: Session, org_id: str, exercise: Exercise) -> None:
    """Two synthetic AD assets so coverage and response planning are populated on first start."""
    if db.query(ADAsset).filter(ADAsset.exercise_id == exercise.id).count():
        return
    db.add_all([
        ADAsset(exercise_id=exercise.id, organization_id=org_id, ref="SAM-1",
                name="Northern SAM site (synthetic)", asset_type="sam",
                latitude=20.15, longitude=85.95, engagement_radius_m=60000,
                min_altitude_m=0, max_altitude_m=25000, readiness="ready", is_synthetic=True),
        ADAsset(exercise_id=exercise.id, organization_id=org_id, ref="AAA-1",
                name="Coastal AAA battery (synthetic)", asset_type="aaa",
                latitude=20.05, longitude=86.20, engagement_radius_m=18000,
                min_altitude_m=0, max_altitude_m=5000, readiness="ready", is_synthetic=True),
    ])
    db.flush()


def _seed_review(db: Session, org_id: str, exercise: Exercise) -> None:
    """A review with one cited finding and one uncited assumption.

    The cited finding names real observation rows from the seeded exercise, so the report
    has something true to resolve on a fresh install and the traceability figure means
    something from the first run.
    """
    if db.query(Review).filter(Review.title.like("EX-ALPHA review%")).first():
        return

    review = Review(
        organization_id=org_id, exercise_id=exercise.id,
        title="EX-ALPHA review — coastal approach",
        description=("After-action review of the recorded exercise. Statements here cite stored "
                     "observation lines from the exercise file."),
        status="in_review", classification="INTERNAL", created_by="analyst@gotham-demo.in",
    )
    db.add(review); db.flush()

    trk_c = db.query(Track).filter(Track.exercise_id == exercise.id,
                                   Track.track_ref == "TRK-C").first()
    gap_obs = []
    if trk_c:
        gap_obs = [o.id for o in db.query(Observation)
                   .filter(Observation.track_id == trk_c.id)
                   .order_by(Observation.observed_at.asc()).limit(3).all()]

    db.add(Finding(
        review_id=review.id, organization_id=org_id,
        title="TRK-C reporting has an internal gap of 135 seconds",
        description=("TRK-C reports at a 45-second cadence, but there is a 135-second stretch "
                     "with no stored observation. The gap is visible in the recording, not "
                     "inferred; the replay shows the last recorded position until reporting "
                     "resumes."),
        kind="evidence", confidence=0.95,
        evidence_refs=[{"kind": "observation", "id": oid} for oid in gap_obs],
        reviewer_status="pending", created_by="analyst@gotham-demo.in",
    ))
    db.add(Finding(
        review_id=review.id, organization_id=org_id,
        title="TRK-B silence at the tail may be a sensor handover",
        description=("TRK-B stops reporting after its fifth fix. The recording does not say why, "
                     "and this build does not infer a cause. Stated as an assumption, with no "
                     "citation, so it cannot be approved until evidence is attached."),
        kind="assumption", confidence=0.4, evidence_refs=[],
        reviewer_status="pending", created_by="analyst@gotham-demo.in",
    ))
    db.flush()
