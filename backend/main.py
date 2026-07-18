"""
Market Analogy Engine — FastAPI Backend
Serves DTW-based similarity analysis to the React frontend.
"""

import os
import yaml
import logging
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

# .env MUSS vor den Router-Imports geladen sein: engine/data_loader loest
# DATA_DIR zur Import-Zeit auf. Expliziter Pfad, damit der Start aus jedem
# Arbeitsverzeichnis funktioniert (Studio-Konsolidierung 2026-07-19).
load_dotenv(Path(__file__).parent / ".env")

from routers import health, markets, analyze, overview, setup_search, atlas, training  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# --- Configuration ---
CONFIG_PATH = Path(__file__).parent / "config.yaml"

def load_config() -> dict:
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)

config = load_config()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown events."""
    logger.info("Market Analogy API starting up ...")
    # Make config available to routers
    app.state.config = config
    app.state.data_dir = Path(os.getenv("DATA_DIR", "./data"))
    app.state.data_dir.mkdir(parents=True, exist_ok=True)
    yield
    logger.info("Market Analogy API shutting down.")


app = FastAPI(
    title="Market Analogy Engine API",
    version="1.0.0",
    lifespan=lifespan,
)

# --- CORS ---
allowed_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in allowed_origins],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# --- Routers ---
app.include_router(health.router, prefix="/api")
app.include_router(markets.router, prefix="/api")
app.include_router(analyze.router, prefix="/api")
app.include_router(overview.router, prefix="/api")
app.include_router(setup_search.router, prefix="/api")
app.include_router(atlas.router, prefix="/api")
app.include_router(training.router, prefix="/api")
