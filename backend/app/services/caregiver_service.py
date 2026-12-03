import logging
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.caregiver_options import MAX_CAREGIVERS_PER_PATIENT
from app.models.caregiver_link_model import CaregiverLink
from app.models.user_model import User
from app.repositories import caregiver_repository, dose_repository
from app.schemas.caregiver_schema import (
    CaregiverInvite,
    CaregiverPermissionsUpdate,
    CaregiverResponse,
    InvitationResponse,
    PatientResponse,
    TodaySummary,
)
from app.services import notification_service
from app.utils.timezone_util import get_today_for_timezone
logger = logging.getLogger(__name__)


def make_caregiver_response(db: Session, link: CaregiverLink):
    # Find the caregiver's name if that email already has an account
    caregiver = caregiver_repository.find_user_by_email(db, link.invited_email)
    caregiver_name = None
    if caregiver is not None:
        caregiver_name = caregiver.full_name

    return CaregiverResponse(
        id=link.id,
        email=link.invited_email,
        caregiver_name=caregiver_name,
        status=link.status,
        can_view_medications=link.can_view_medications,
        can_view_health=link.can_view_health,
        receive_missed_alerts=link.receive_missed_alerts,
        created_at=link.created_at,
    )


def make_patient_response(db: Session, link: CaregiverLink):
    patient = caregiver_repository.find_user_by_id(db, link.patient_id)

    return PatientResponse(
        id=link.id,
        patient_id=link.patient_id,
        patient_name=patient.full_name,
        patient_email=patient.email,
        status=link.status,
        can_view_medications=link.can_view_medications,
        can_view_health=link.can_view_health,
        receive_missed_alerts=link.receive_missed_alerts,
        created_at=link.created_at,
    )


def make_invitation_response(db: Session, link: CaregiverLink):
    patient = caregiver_repository.find_user_by_id(db, link.patient_id)

    return InvitationResponse(
        id=link.id,
        patient_name=patient.full_name,
        patient_email=patient.email,
        can_view_medications=link.can_view_medications,
        can_view_health=link.can_view_health,
        receive_missed_alerts=link.receive_missed_alerts,
        created_at=link.created_at,
    )


# ---------------- Patient side ----------------
def send_invitation_push(db: Session, patient: User, link: CaregiverLink):
    # Only people who already have an account can get a push
    invitee = caregiver_repository.find_user_by_email(db, link.invited_email)
    if invitee is None:
        return

    title = "Caregiver invitation"
    body = patient.full_name + " invited you to be their caregiver"
    data = {"type": "caregiver_invitation", "link_id": link.id}

    # A push problem must never stop the invitation
    try:
        notification_service.send_push_to_user(db, invitee.id, title, body, data)
    except Exception:
        logger.exception("Failed to send invitation push")
        db.rollback()

def invite_caregiver(db: Session, user: User, data: CaregiverInvite):
    email = data.email.strip().lower()

    if email == user.email.lower():
        raise HTTPException(status_code=400, detail="You cannot invite yourself")

    existing = caregiver_repository.get_link_by_patient_and_email(db, user.id, email)
    if existing is not None:
        if existing.status == "pending":
            raise HTTPException(
                status_code=409, detail="You have already invited this person"
            )
        if existing.status == "accepted":
            raise HTTPException(
                status_code=409, detail="This person is already your caregiver"
            )

    # Count the caregivers this patient already has (pending and accepted)
    active_links = caregiver_repository.get_active_links_by_patient(db, user.id)
    if len(active_links) >= MAX_CAREGIVERS_PER_PATIENT:
        raise HTTPException(
            status_code=400,
            detail="You can have at most "
            + str(MAX_CAREGIVERS_PER_PATIENT)
            + " caregivers",
        )

    if existing is not None:
        # The old invitation was rejected, so we send it again
        link = existing
        link.caregiver_id = None
        link.status = "pending"
    else:
        link = CaregiverLink(patient_id=user.id, invited_email=email)

    link.can_view_medications = data.can_view_medications
    link.can_view_health = data.can_view_health
    link.receive_missed_alerts = data.receive_missed_alerts

    saved = caregiver_repository.save_link(db, link)
    send_invitation_push(db, user, saved)
    return make_caregiver_response(db, saved)


def list_my_caregivers(db: Session, user: User):
    links = caregiver_repository.get_active_links_by_patient(db, user.id)

    result = []
    for link in links:
        result.append(make_caregiver_response(db, link))
    return result


def update_permissions(
    db: Session, user: User, link_id: int, data: CaregiverPermissionsUpdate
):
    link = caregiver_repository.get_link_by_id(db, link_id)

    # Only the patient who owns the link can change permissions
    if link is None or link.patient_id != user.id or link.status == "rejected":
        raise HTTPException(status_code=404, detail="Caregiver not found")

    link.can_view_medications = data.can_view_medications
    link.can_view_health = data.can_view_health
    link.receive_missed_alerts = data.receive_missed_alerts

    saved = caregiver_repository.save_link(db, link)
    return make_caregiver_response(db, saved)


def remove_caregiver(db: Session, user: User, link_id: int):
    link = caregiver_repository.get_link_by_id(db, link_id)

    if link is None or link.patient_id != user.id:
        raise HTTPException(status_code=404, detail="Caregiver not found")

    caregiver_repository.delete_link(db, link)


# ---------------- Invited person side ----------------


def get_invitation_or_404(db: Session, user: User, link_id: int):
    link = caregiver_repository.get_link_by_id(db, link_id)

    # The invitation must be pending and sent to this user's email
    if link is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if link.status != "pending":
        raise HTTPException(status_code=404, detail="Invitation not found")
    if link.invited_email != user.email.lower():
        raise HTTPException(status_code=404, detail="Invitation not found")

    return link


def list_my_invitations(db: Session, user: User):
    links = caregiver_repository.get_pending_invitations_by_email(
        db, user.email.lower()
    )

    result = []
    for link in links:
        result.append(make_invitation_response(db, link))
    return result


def accept_invitation(db: Session, user: User, link_id: int):
    link = get_invitation_or_404(db, user, link_id)

    link.caregiver_id = user.id
    link.status = "accepted"

    saved = caregiver_repository.save_link(db, link)
    return make_patient_response(db, saved)


def reject_invitation(db: Session, user: User, link_id: int):
    link = get_invitation_or_404(db, user, link_id)

    link.status = "rejected"
    caregiver_repository.save_link(db, link)


# ---------------- Caregiver side ----------------


def make_today_summary(db: Session, patient: User):
    today = get_today_for_timezone(patient.timezone)
    rows = dose_repository.get_doses_for_day(db, patient.id, today)

    taken = 0
    skipped = 0
    missed = 0
    pending = 0
    for row in rows:
        status_text = row[0].status
        if status_text == "taken":
            taken = taken + 1
        elif status_text == "skipped":
            skipped = skipped + 1
        elif status_text == "missed":
            missed = missed + 1
        elif status_text == "pending":
            pending = pending + 1

    return TodaySummary(
        total=len(rows), taken=taken, skipped=skipped, missed=missed, pending=pending
    )


def list_my_patients(db: Session, user: User):
    links = caregiver_repository.get_patients_by_caregiver(db, user.id)

    result = []
    for link in links:
        response = make_patient_response(db, link)
        # The today summary is shown only if the caregiver may see medications
        if link.can_view_medications:
            patient = caregiver_repository.find_user_by_id(db, link.patient_id)
            response.today = make_today_summary(db, patient)
        result.append(response)
    return result


def leave_patient(db: Session, user: User, link_id: int):
    link = caregiver_repository.get_link_by_id(db, link_id)

    if link is None or link.caregiver_id != user.id or link.status != "accepted":
        raise HTTPException(status_code=404, detail="Patient not found")

    caregiver_repository.delete_link(db, link)