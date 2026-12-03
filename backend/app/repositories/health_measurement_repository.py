from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.health_measurement_model import HealthMeasurement


def save_measurement(db: Session, measurement: HealthMeasurement):
    db.add(measurement)
    db.commit()
    db.refresh(measurement)
    return measurement


def get_measurement_by_id(db: Session, measurement_id: int, user_id: int):
    query = select(HealthMeasurement).where(
        HealthMeasurement.id == measurement_id,
        HealthMeasurement.user_id == user_id,
    )
    return db.scalar(query)


def get_measurements(db: Session, user_id: int, measurement_type, start, end, limit):
    query = select(HealthMeasurement).where(HealthMeasurement.user_id == user_id)
    if measurement_type is not None:
        query = query.where(HealthMeasurement.measurement_type == measurement_type)
    if start is not None:
        query = query.where(HealthMeasurement.measured_at >= start)
    if end is not None:
        query = query.where(HealthMeasurement.measured_at < end)
    # Newest first
    query = query.order_by(desc(HealthMeasurement.measured_at), desc(HealthMeasurement.id))
    query = query.limit(limit)
    return list(db.scalars(query).all())


def get_latest_measurement(db: Session, user_id: int, measurement_type: str):
    query = select(HealthMeasurement).where(
        HealthMeasurement.user_id == user_id,
        HealthMeasurement.measurement_type == measurement_type,
    )
    query = query.order_by(desc(HealthMeasurement.measured_at), desc(HealthMeasurement.id))
    query = query.limit(1)
    return db.scalar(query)


def delete_measurement(db: Session, measurement: HealthMeasurement):
    db.delete(measurement)
    db.commit()