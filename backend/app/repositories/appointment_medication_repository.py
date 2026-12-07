from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.appointment_medication_model import AppointmentMedication
from app.models.medication_model import Medication


def get_medications_for_appointment(db: Session, appointment_id: int):
    query = select(Medication).join(
        AppointmentMedication, AppointmentMedication.medication_id == Medication.id
    )
    query = query.where(AppointmentMedication.appointment_id == appointment_id)
    query = query.order_by(Medication.name)
    return list(db.scalars(query).all())


def set_medications_for_appointment(db: Session, appointment_id: int, medication_ids):
    # Remove the old list, then save the new one
    statement = delete(AppointmentMedication).where(
        AppointmentMedication.appointment_id == appointment_id
    )
    db.execute(statement)

    for medication_id in medication_ids:
        link = AppointmentMedication(
            appointment_id=appointment_id, medication_id=medication_id
        )
        db.add(link)

    db.commit()