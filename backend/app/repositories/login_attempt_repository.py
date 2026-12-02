from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.login_attempt_model import LoginAttempt


def count_failed_by_email(db: Session, email: str, since):
    query = select(func.count(LoginAttempt.id)).where(
        LoginAttempt.email == email,
        LoginAttempt.created_at >= since,
    )
    return db.scalar(query)


def count_failed_by_ip(db: Session, ip_address: str, since):
    query = select(func.count(LoginAttempt.id)).where(
        LoginAttempt.ip_address == ip_address,
        LoginAttempt.created_at >= since,
    )
    return db.scalar(query)


def add_failed_attempt(db: Session, email: str, ip_address: str, created_at):
    attempt = LoginAttempt(email=email, ip_address=ip_address, created_at=created_at)
    db.add(attempt)
    db.commit()


def clear_attempts_for_email(db: Session, email: str):
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == email))
    db.commit()


def delete_old_attempts(db: Session, before):
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < before))
    db.commit()