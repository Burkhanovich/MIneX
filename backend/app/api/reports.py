"""
backend/app/api/reports.py — Export endpoints (Excel/PDF).
Could-have: PDF generation via ReportLab.
"""
import random
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
import io
from ..core.security import require_permission

router = APIRouter()


@router.get("/export/excel")
async def export_excel(user: dict = Depends(require_permission("read:reports"))):
    """Export tickets to Excel. Requires openpyxl."""
    try:
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Tortish Tickets"
        headers = ["Ticket #", "Mashina", "Tara (kg)", "Brutto (kg)",
                   "Netto (kg)", "Vaqt", "Holat", "[SINTETIK MA'LUMOT]"]
        ws.append(headers)
        for i in range(20):
            tare   = random.randint(11000, 14000)
            brutto = tare + random.randint(18000, 28000)
            ws.append([
                f"WB01-{i+1:04d}",
                f"10-A-00{random.randint(1,6)}",
                tare, brutto, brutto - tare,
                "2026-08-12",
                random.choice(["ok", "check"]),
                "SINTETIK",
            ])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=mineos_tickets.xlsx"},
        )
    except ImportError:
        return {"error": "openpyxl o'rnatilmagan"}
