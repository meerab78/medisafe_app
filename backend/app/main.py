import logging
import os
import time
import uuid

from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.cors import get_cors_origins
from fastapi import FastAPI
from app.core.exception_handlers import register_exception_handlers
from app.routes import (
    auth_routes,
    appointment_routes,
    caregiver_routes,
    caregiver_code_routes,
    caregiver_view_routes,
    device_routes,
    dose_routes,
    health_routes,
    internal_routes,
    medication_routes,
    medication_wizard_routes,
    options_routes,
    schedule_routes,
    refill_routes,
    user_settings_routes,
    user_routes,
    as_needed_routes
)
from app.routes import health_measurement_routes
from app.routes import report_routes


app = FastAPI(title="Medisafe API", version="0.1.0")


# ---------------- Request logs ----------------
logging.basicConfig(level=logging.INFO)
request_logger = logging.getLogger("medisafe.requests")


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    # Every request gets a short id. The app can also send its own.
    request_id = request.headers.get("X-Request-ID")
    if not request_id:
        request_id = uuid.uuid4().hex[:12]

    started = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - started) * 1000)

    response.headers["X-Request-ID"] = request_id
    # One line per request in the Vercel logs
    request_logger.info(
        "%s %s %s %sms id=%s",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
        request_id,
    )
    return response


# ---------------- CORS (only for a future web dashboard) ----------------
# Set CORS_ORIGINS on Vercel, for example: https://my-dashboard.vercel.app
cors_origins = get_cors_origins(os.environ.get("CORS_ORIGINS"))
if len(cors_origins) > 0:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "ETag"],
    )

register_exception_handlers(app)

app.include_router(health_routes.router)
app.include_router(auth_routes.router)
app.include_router(user_routes.router)
app.include_router(medication_routes.router)
app.include_router(schedule_routes.router)
app.include_router(dose_routes.router)
app.include_router(device_routes.router)
app.include_router(internal_routes.router)
app.include_router(report_routes.router)
app.include_router(options_routes.router)
app.include_router(medication_wizard_routes.router)
app.include_router(appointment_routes.router)
app.include_router(refill_routes.router)
app.include_router(user_settings_routes.router)
app.include_router(caregiver_routes.router)
app.include_router(caregiver_view_routes.router)
app.include_router(caregiver_code_routes.router)
app.include_router(health_measurement_routes.router)
app.include_router(as_needed_routes.router)
@app.get("/")
def health_check():
    return {"success": True, "message": "Medisafe API is running"}