import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.repositories import (
    caregiver_repository,
    device_repository,
    dose_repository,
    refill_repository,
    user_settings_repository,
)
from app.schemas.job_schema import MissedDoseJobResponse
from app.services import (
    caregiver_service,
    dose_service,
    notification_service,
    user_settings_service,
)
from app.utils.timezone_util import get_today_for_timezone, get_zone

logger = logging.getLogger(__name__)

# One run handles at most this many doses, so the request finishes quickly
MAX_DOSES_PER_RUN = 500

# One run creates doses for at most this many users
MAX_USERS_PER_RUN = 200

# The alert text shows at most this many medicine names
MAX_NAMES_IN_ALERT = 3

# Phones that have not opened the app for this many days lose their push token
DEVICE_MAX_UNUSED_DAYS = 60

# Daily pushes are sent once a day, after this hour (user's own time)
LOW_STOCK_HOUR = 9
SUMMARY_HOUR = 21


def create_todays_doses(db: Session):
    # Doses are normally created when the user opens Today.
    # If the user never opens the app, we create them here, so they can become "missed".
    users = dose_repository.get_users_with_active_schedules(db, MAX_USERS_PER_RUN)

    for user in users:
        try:
            today = get_today_for_timezone(user.timezone)
            dose_service.generate_doses_for_day(db, user, today)
        except Exception:
            # A problem with one user must not stop the others
            logger.exception("Failed to create doses for a user")
            db.rollback()


def collect_missed_by_patient(db: Session, doses):
    # One query for all medications, instead of one query for every dose
    medication_ids = []
    for dose in doses:
        if dose.medication_id not in medication_ids:
            medication_ids.append(dose.medication_id)
    medications = dose_repository.get_medications_by_ids(db, medication_ids)

    # Returns a dictionary: patient id -> {"count": number of doses, "names": medicine names}
    missed_by_patient = {}
    for dose in doses:
        medication = medications.get(dose.medication_id)
        if medication is None:
            continue

        patient_id = medication.user_id
        if patient_id not in missed_by_patient:
            missed_by_patient[patient_id] = {"count": 0, "names": []}

        info = missed_by_patient[patient_id]
        info["count"] = info["count"] + 1
        if medication.name not in info["names"]:
            info["names"].append(medication.name)

    return missed_by_patient


def make_alert_body(patient_name: str, info):
    count = info["count"]
    if count == 1:
        dose_text = "1 dose"
    else:
        dose_text = str(count) + " doses"

    names = info["names"]
    shown_names = names[:MAX_NAMES_IN_ALERT]
    names_text = ", ".join(shown_names)
    if len(names) > MAX_NAMES_IN_ALERT:
        names_text = names_text + " and more"

    return patient_name + " missed " + dose_text + " (" + names_text + ")"


def send_missed_alerts(db: Session, missed_by_patient):
    alerts_sent = 0

    for patient_id in missed_by_patient:
        info = missed_by_patient[patient_id]

        patient = caregiver_repository.find_user_by_id(db, patient_id)
        if patient is None:
            continue

        caregiver_ids = caregiver_repository.get_alert_caregiver_ids(db, patient_id)
        if len(caregiver_ids) == 0:
            continue

        title = "Missed dose"
        body = make_alert_body(patient.full_name, info)
        data = {"type": "missed_dose", "patient_id": patient_id}

        # One push per caregiver for this patient, even if many doses were missed
        for caregiver_id in caregiver_ids:
            sent = notification_service.send_push_to_user(
                db, caregiver_id, title, body, data
            )
            alerts_sent = alerts_sent + sent

    return alerts_sent


def remove_old_devices(db: Session) -> int:
    before = datetime.now(timezone.utc) - timedelta(days=DEVICE_MAX_UNUSED_DAYS)
    return device_repository.delete_devices_not_seen_since(db, before)


# ---------------- Daily low-stock reminder ----------------


def make_low_stock_body(medications, show_names: bool) -> str:
    count = len(medications)

    # Privacy: the medicine names are hidden on the lock screen
    if not show_names:
        if count == 1:
            return "1 medicine is running low"
        return str(count) + " medicines are running low"

    names = []
    for medication in medications:
        names.append(medication.name)
    names_text = ", ".join(names[:MAX_NAMES_IN_ALERT])
    if count > MAX_NAMES_IN_ALERT:
        names_text = names_text + " and more"

    if count == 1:
        return names_text + " is running low"
    return names_text + " are running low"


def send_low_stock_alert(db: Session, user, user_settings) -> bool:
    # Returns True if the user had something to be reminded about
    if not user_settings.refill_alerts_enabled:
        return False

    medications = refill_repository.get_low_stock_medications(db, user.id)
    if len(medications) == 0:
        return False

    body = make_low_stock_body(medications, user_settings.show_names_on_lock_screen)
    data = {"type": "low_stock"}
    notification_service.send_push_to_user(db, user.id, "Refill reminder", body, data)
    return True


# ---------------- Daily caregiver summary ----------------


def make_summary_body(patient_name: str, summary) -> str:
    text = (
        patient_name
        + " took "
        + str(summary.taken)
        + " of "
        + str(summary.total)
        + " doses today"
    )
    if summary.missed > 0:
        text = text + " (" + str(summary.missed) + " missed)"
    return text


def send_daily_summary(db: Session, patient) -> bool:
    # Returns True if the summary went to at least one caregiver
    caregiver_ids = caregiver_repository.get_alert_caregiver_ids(db, patient.id)
    if len(caregiver_ids) == 0:
        return False

    summary = caregiver_service.make_today_summary(db, patient)
    if summary.total == 0:
        return False

    body = make_summary_body(patient.full_name, summary)
    data = {"type": "daily_summary", "patient_id": patient.id}
    for caregiver_id in caregiver_ids:
        notification_service.send_push_to_user(
            db, caregiver_id, "Daily summary", body, data
        )
    return True


def run_daily_alerts(db: Session, now=None):
    # "now" can be given by tests. Normally it is the current time.
    if now is None:
        now = datetime.now(timezone.utc)

    users = dose_repository.get_users_with_active_schedules(db, MAX_USERS_PER_RUN)
    low_stock_alerts = 0
    daily_summaries = 0

    for user in users:
        try:
            local_now = now.astimezone(get_zone(user.timezone))
            today = local_now.date()
            user_settings = user_settings_service.get_or_create_settings(db, user)

            # Low-stock reminder: once a day, after 9 in the morning
            if (
                local_now.hour >= LOW_STOCK_HOUR
                and user_settings.last_low_stock_alert_on != today
            ):
                if send_low_stock_alert(db, user, user_settings):
                    low_stock_alerts = low_stock_alerts + 1
                user_settings.last_low_stock_alert_on = today
                user_settings_repository.save_settings(db, user_settings)

            # Caregiver summary: once a day, after 9 at night
            if (
                local_now.hour >= SUMMARY_HOUR
                and user_settings.last_summary_alert_on != today
            ):
                if send_daily_summary(db, user):
                    daily_summaries = daily_summaries + 1
                user_settings.last_summary_alert_on = today
                user_settings_repository.save_settings(db, user_settings)
        except Exception:
            # A problem with one user must not stop the others
            logger.exception("Failed to send daily alerts for a user")
            db.rollback()

    return low_stock_alerts, daily_summaries


def mark_missed_doses(db: Session):
    # Step 1: make sure today's doses exist, even if nobody opened the app
    create_todays_doses(db)

    # Step 2: find the overdue pending doses
    grace = timedelta(minutes=settings.missed_dose_grace_minutes)
    cutoff = datetime.now(timezone.utc) - grace

    doses = dose_repository.get_overdue_pending_doses(db, cutoff, MAX_DOSES_PER_RUN)

    # Collect the details first, then change the status
    missed_by_patient = collect_missed_by_patient(db, doses)

    for dose in doses:
        dose.status = "missed"

    dose_repository.commit(db)

    # Step 3: the doses are saved. A problem with the alerts must not break the job.
    alerts_sent = 0
    try:
        alerts_sent = send_missed_alerts(db, missed_by_patient)
    except Exception:
        logger.exception("Failed to send missed dose alerts")
        db.rollback()

    # Step 4: remove push tokens of phones not seen for a long time
    try:
        removed = remove_old_devices(db)
        if removed > 0:
            logger.info("Removed %s old device tokens", removed)
    except Exception:
        logger.exception("Failed to remove old device tokens")
        db.rollback()

    # Step 5: daily low-stock reminders and caregiver summaries
    low_stock_alerts = 0
    daily_summaries = 0
    try:
        low_stock_alerts, daily_summaries = run_daily_alerts(db)
    except Exception:
        logger.exception("Failed to send daily alerts")
        db.rollback()

    return MissedDoseJobResponse(
        missed_count=len(doses),
        checked_before=cutoff,
        alerts_sent=alerts_sent,
        low_stock_alerts=low_stock_alerts,
        daily_summaries=daily_summaries,
    )