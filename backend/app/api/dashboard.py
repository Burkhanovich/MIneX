"""
backend/app/api/dashboard.py — Dashboard KPI endpoints.

All data from simulation mode is tagged with simulation_mode=True.
"""
import random
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends
from ..core.config import settings
from ..core.security import get_current_user

router = APIRouter()


@router.get("/kpi")
async def get_kpi(user: dict = Depends(get_current_user)):
    """Real-time KPI cards for dashboard header."""
    # In production: query DB for today's totals.
    # In simulation: generate plausible synthetic values.
    now = datetime.now(timezone.utc)
    return {
        "simulation_mode": settings.SIMULATION_MODE,
        "warning": "SINTETIK MA'LUMOT — real operatsion ko'rsatkich emas" if settings.SIMULATION_MODE else None,
        "as_of": now.isoformat(),
        "today_volume_m3": round(random.uniform(850, 1200), 1) if settings.SIMULATION_MODE else 0,
        "today_trips": random.randint(40, 80) if settings.SIMULATION_MODE else 0,
        "active_vehicles": random.randint(4, 6) if settings.SIMULATION_MODE else 0,
        "shift": "A" if now.hour < 12 else "B",
        "discrepancy_pct": round(random.uniform(1.2, 7.5), 1) if settings.SIMULATION_MODE else 0,
        "discrepancy_status": "check" if random.random() > 0.6 else "ok",
    }


@router.get("/chart/weekly-volume")
async def weekly_volume(user: dict = Depends(get_current_user)):
    """7-day volume comparison: AI vs Weighbridge."""
    days = []
    base = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    for i in range(6, -1, -1):
        day = base - timedelta(days=i)
        ai_vol   = round(random.uniform(800, 1300), 1)
        scale_vol = round(ai_vol * random.uniform(0.93, 1.07), 1)
        days.append({
            "date":          day.strftime("%Y-%m-%d"),
            "ai_volume_m3":  ai_vol,
            "scale_volume_m3": scale_vol,
            "discrepancy_pct": round(abs(ai_vol - scale_vol) / scale_vol * 100, 1),
            "is_simulation": True,
        })
    return {"data": days, "simulation_mode": settings.SIMULATION_MODE}


@router.get("/reconciliation/summary")
async def reconciliation_summary(user: dict = Depends(get_current_user)):
    """Control loop summary for current shift."""
    ai_vol   = round(random.uniform(300, 600), 1)
    scale_kg = round(ai_vol * random.uniform(750, 850), 0)  # kg
    scale_vol = round(scale_kg / 800, 1)
    discrepancy = round(abs(ai_vol - scale_vol) / max(scale_vol, 1) * 100, 1)
    return {
        "shift": "A",
        "ai_volume_m3": ai_vol,
        "scale_weight_kg": scale_kg,
        "scale_volume_m3": scale_vol,
        "discrepancy_pct": discrepancy,
        "status": "check" if discrepancy > 5.0 else "ok",
        "simulation_mode": True,
        "warning": "SINTETIK MA'LUMOT",
    }
