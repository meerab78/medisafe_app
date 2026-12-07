from datetime import datetime

from pydantic import BaseModel


class MissedDoseJobResponse(BaseModel):
    missed_count: int
    checked_before: datetime
    # How many push messages were delivered to caregivers
    alerts_sent: int = 0
    # How many patients got the daily low-stock reminder in this run
    low_stock_alerts: int = 0
    # How many patients' daily summaries went to their caregivers in this run
    daily_summaries: int = 0