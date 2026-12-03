from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MeasurementCreate(BaseModel):
    # Allowed values: "blood_pressure", "blood_glucose", "weight"
    measurement_type: Literal["blood_pressure", "blood_glucose", "weight"]
    # Blood pressure: systolic (upar wala). Glucose and weight: the main value.
    value_1: float
    # Blood pressure only: diastolic (neeche wala). Leave it out for other types.
    value_2: float | None = None
    # Leave it out to use the normal unit (mmHg, mg/dL or kg)
    unit: str | None = None
    # Leave it out to use the current time
    measured_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=500)


class MeasurementResponse(BaseModel):
    id: int
    measurement_type: str
    value_1: float
    value_2: float | None
    unit: str
    measured_at: datetime
    notes: str | None
    # Ready to show in the app. Example: "120/80 mmHg" or "72.5 kg"
    display: str


class LatestMeasurementsResponse(BaseModel):
    blood_pressure: MeasurementResponse | None
    blood_glucose: MeasurementResponse | None
    weight: MeasurementResponse | None