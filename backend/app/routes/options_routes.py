import hashlib
import json

from fastapi import APIRouter, Header, Response
from fastapi.encoders import jsonable_encoder

from app.schemas.options_schema import (
    AppointmentWizardResponse,
    MedicationWizardResponse,
)
from app.schemas.response_schema import ApiResponse
from app.services import options_service

router = APIRouter(prefix="/options", tags=["Options"])


def make_etag(wizard) -> str:
    # The same wizard always gives the same text, so the same ETag
    text = json.dumps(jsonable_encoder(wizard), sort_keys=True)
    return '"' + hashlib.sha256(text.encode("utf-8")).hexdigest()[:32] + '"'


@router.get("/medication-wizard", response_model=ApiResponse[MedicationWizardResponse])
def get_medication_wizard(
    response: Response,
    if_none_match: str | None = Header(default=None),
):
    # Public endpoint: it only returns options, no user data
    wizard = options_service.build_medication_wizard()
    etag = make_etag(wizard)

    # The app already has this exact wizard: send nothing (304)
    if if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag})

    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "no-cache"
    return ApiResponse(message="Medication wizard fetched successfully", data=wizard)


@router.get("/appointment-wizard", response_model=ApiResponse[AppointmentWizardResponse])
def get_appointment_wizard(
    response: Response,
    if_none_match: str | None = Header(default=None),
):
    # Public endpoint: it only returns options, no user data
    wizard = options_service.build_appointment_wizard()
    etag = make_etag(wizard)

    if if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag})

    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "no-cache"
    return ApiResponse(message="Appointment wizard fetched successfully", data=wizard)