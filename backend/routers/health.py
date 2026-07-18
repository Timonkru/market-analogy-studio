"""Health check endpoint."""

from datetime import datetime
from fastapi import APIRouter, Request

from engine.data_loader import get_available_markets
from schemas.responses import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(request: Request):
    markets = get_available_markets()
    return HealthResponse(
        status="ok",
        markets_loaded=len(markets),
        last_data_update=datetime.now().isoformat(),
    )
