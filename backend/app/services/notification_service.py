"""
backend/app/services/notification_service.py — Ogohlantirish servisi.

Supports: Telegram Bot API.
Future: SMS gateway (Could-have).
"""
import logging
from typing import Optional
import httpx

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id   = chat_id
        self.enabled   = bool(bot_token and chat_id)

    async def send_telegram(self, text: str) -> bool:
        if not self.enabled:
            logger.debug("Telegram sozlanmagan, xabar o'tkazib yuborildi")
            return False
        try:
            url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(url, json={
                    "chat_id": self.chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                })
            return resp.status_code == 200
        except Exception as exc:
            logger.error("Telegram xato: %s", exc)
            return False

    # ---- Message templates -----------------------------------------------
    @staticmethod
    def reconciliation_alert(discrepancy_pct: float, period: str) -> str:
        return (
            f"⚠️ <b>NOMUVOFIQLIK: {discrepancy_pct:.1f}%</b>\n"
            f"Davr: {period}\n"
            f"AI va tarozi ko'rsatkichlari chegara ({5}%)dan oshdi.\n"
            f"Darhol tekshiring!"
        )

    @staticmethod
    def geofence_alert(plate: str, lat: float, lon: float) -> str:
        return (
            f"🚨 <b>GEOFENS BUZILDI</b>\n"
            f"Mashina: <b>{plate}</b>\n"
            f"Koordinata: {lat:.5f}, {lon:.5f}\n"
            f"Kon chegarasidan chiqib ketdi!"
        )

    @staticmethod
    def speed_alert(plate: str, speed: float, limit: float) -> str:
        return (
            f"🚗 <b>TEZLIK OSHIRILDI</b>\n"
            f"Mashina: <b>{plate}</b>\n"
            f"Tezlik: <b>{speed:.0f} km/soat</b> (chegara: {limit:.0f})\n"
        )
