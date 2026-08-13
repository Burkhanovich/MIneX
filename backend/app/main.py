"""
backend/app/main.py — FastAPI application entry point.

All endpoints return simulation data unless real hardware is connected.
Simulation mode is indicated by SIMULATION_MODE=true in config.
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Configured before the local imports below: fleet_simulation's module-level
# singleton runs its first dispatch decisions (FleetDispatcher.dispatch) at
# import time, and Python's logging drops INFO records until basicConfig()
# has run — those first 10 "dispatch truck=..." lines were being silently
# swallowed.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

from .core.config import settings
from .core.db import SessionLocal, engine
from .core.seed import seed_demo_data
from .models.database import Base
from .services.fleet_simulation import fleet_simulation

if settings.DEBUG:
    logging.getLogger().setLevel(logging.DEBUG)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Dispatcher AI %s ishga tushmoqda...", settings.APP_VERSION)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_demo_data(db)
    if settings.SIMULATION_MODE:
        logger.warning(
            "=" * 60 + "\n" +
            "SIMULYATSIYA REJIMI FAOL\n" +
            "Barcha ma'lumotlar sintetik — real operatsion ma'lumot emas!\n" +
            "=" * 60
        )
    await fleet_simulation.start()
    yield
    await fleet_simulation.stop()
    logger.info("Dispatcher AI to'xtatildi.")


app = FastAPI(
    title="Dispatcher AI API",
    version=settings.APP_VERSION,
    description=(
        "Ko'mir koni uchun raqamli hajm-nazorat va boshqaruv platformasi. "
        "MUHIM: Simulyatsiya rejimidagi barcha ma'lumotlar sintetik."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["System"])
async def health():
    return {
        "status": "ok",
        "version": settings.APP_VERSION,
        "simulation_mode": settings.SIMULATION_MODE,
        "warning": "SIMULATION DATA — NOT REAL OPERATIONAL DATA" if settings.SIMULATION_MODE else None,
    }


# --- Import and register routers ---
from .api import weighbridge, vehicles, gps, dashboard, employees, reports, auth  # noqa: E402
app.include_router(auth.router,        prefix="/api/v1/auth",        tags=["Auth"])
app.include_router(weighbridge.router, prefix="/api/v1/weighbridge", tags=["Tarozi"])
app.include_router(vehicles.router,    prefix="/api/v1/vehicles",    tags=["Mashinalar"])
app.include_router(gps.router,         prefix="/api/v1/gps",         tags=["GPS"])
app.include_router(dashboard.router,   prefix="/api/v1/dashboard",   tags=["Dashboard"])
app.include_router(employees.router,   prefix="/api/v1/employees",   tags=["Xodimlar"])
app.include_router(reports.router,     prefix="/api/v1/reports",     tags=["Hisobotlar"])
