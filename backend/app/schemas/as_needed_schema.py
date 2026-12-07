from datetime import datetime

from pydantic import BaseModel

from app.schemas.dose_schema import DoseResponse


class TakeNowRequest(BaseModel):
    # The time the medicine was really taken. Leave it out to use the current time.
    taken_at: datetime | None = None


class TakeNowResponse(BaseModel):
    dose: DoseResponse
    # How many times this medicine was taken today (including this one)
    taken_today: int