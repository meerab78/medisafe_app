import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.caregiver_options import MAX_CAREGIVERS_PER_PATIENT
from app.models.caregiver_invite_code_model import CaregiverInviteCode
from app.models.caregiver_link_model import CaregiverLink
from app.models.user_model import User
from app.repositories import caregiver_repository, login_attempt_repository
from app.schemas.caregiver_schema import (
    CaregiverCodeCreate,
    CaregiverCodeResponse,
    JoinRequest,
)
from app.services import caregiver_service

CODE_DAYS = 7
MAX_ACTIVE_CODES = 3
MAX_WRONG_CODES = 10
LOCK_MINUTES = 15


def make_unique_code(db: Session):
    for attempt in range(20):
        number = secrets.randbelow(900000) + 100000
        code = str(number)
        if caregiver_repository.get_code(db, code) is None:
            return code
    raise HTTPException(
        status_code=500, detail="Could not create a code. Please try again."
    )


def create_invite_code(db: Session, user: User, data: CaregiverCodeCreate):
    now = datetime.now(timezone.utc)
    caregiver_repository.delete_expired_codes(db, now)

    active_codes = caregiver_repository.count_active_codes(db, user.id, now)
    if active_codes >= MAX_ACTIVE_CODES:
        raise HTTPException(
            status_code=400,
            detail="You already have "
            + str(MAX_ACTIVE_CODES)
            + " active codes. Wait until they expire or are used.",
        )

    links = caregiver_repository.get_active_links_by_patient(db, user.id)
    if len(links) + active_codes >= MAX_CAREGIVERS_PER_PATIENT:
        raise HTTPException(
            status_code=400,
            detail="You can have at most "
            + str(MAX_CAREGIVERS_PER_PATIENT)
            + " caregivers",
        )

    code_row = CaregiverInviteCode(
        patient_id=user.id,
        code=make_unique_code(db),
        can_view_medications=data.can_view_medications,
        can_view_health=data.can_view_health,
        receive_missed_alerts=data.receive_missed_alerts,
        expires_at=now + timedelta(days=CODE_DAYS),
    )
    saved = caregiver_repository.save_code(db, code_row)

    return CaregiverCodeResponse(
        code=saved.code,
        expires_at=saved.expires_at,
        can_view_medications=saved.can_view_medications,
        can_view_health=saved.can_view_health,
        receive_missed_alerts=saved.receive_missed_alerts,
    )


def join_with_code(db: Session, user: User, data: JoinRequest):
    now = datetime.now(timezone.utc)

    # Wrong codes are counted, so nobody can guess a code by trying many times
    attempt_key = "join:" + str(user.id)
    since = now - timedelta(minutes=LOCK_MINUTES)
    wrong_count = login_attempt_repository.count_failed_by_email(db, attempt_key, since)
    if wrong_count >= MAX_WRONG_CODES:
        raise HTTPException(
            status_code=429,
            detail="Too many wrong codes. Please try again in 15 minutes.",
        )

    code_row = caregiver_repository.get_code(db, data.code.strip())

    expired = True
    if code_row is not None:
        expires_at = code_row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        expired = expires_at <= now

    if code_row is None or expired:
        login_attempt_repository.add_failed_attempt(db, attempt_key, "join", now)
        raise HTTPException(status_code=404, detail="Invalid or expired code")

    patient_id = code_row.patient_id
    if patient_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot use your own code")

    email = user.email.lower()
    existing = caregiver_repository.get_link_by_patient_and_email(db, patient_id, email)
    if existing is not None and existing.status == "accepted":
        raise HTTPException(
            status_code=409, detail="You are already a caregiver of this person"
        )

    if existing is None:
        links = caregiver_repository.get_active_links_by_patient(db, patient_id)
        if len(links) >= MAX_CAREGIVERS_PER_PATIENT:
            raise HTTPException(
                status_code=400,
                detail="This person already has the maximum number of caregivers",
            )
        link = CaregiverLink(patient_id=patient_id, invited_email=email)
    else:
        link = existing

    link.caregiver_id = user.id
    link.status = "accepted"
    link.can_view_medications = code_row.can_view_medications
    link.can_view_health = code_row.can_view_health
    link.receive_missed_alerts = code_row.receive_missed_alerts
    saved = caregiver_repository.save_link(db, link)

    # The code works only once
    caregiver_repository.delete_code(db, code_row)
    login_attempt_repository.clear_attempts_for_email(db, attempt_key)

    return caregiver_service.make_patient_response(db, saved)