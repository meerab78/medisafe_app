from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.connection import get_db
from app.models.user_model import User
from app.schemas.as_needed_schema import TakeNowRequest, TakeNowResponse
from app.schemas.response_schema import ApiResponse
from app.services import as_needed_service

router = APIRouter(tags=["Doses"])


@router.post(
    "/medications/{medication_id}/take-now",
    response_model=ApiResponse[TakeNowResponse],
    status_code=201,
)
def take_as_needed_now(
    medication_id: int,
    data: TakeNowRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if data is None:
        data = TakeNowRequest()
    result = as_needed_service.take_now(db, current_user, medication_id, data)
    return ApiResponse(message="Dose saved", data=result)