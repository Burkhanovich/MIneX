"""
backend/app/services/ai_counter_service.py — Modul 02: AI-video tahlil servisi.

Architecture:
  - Edge device (Jetson Orin Nano) runs YOLOv8 fine-tuned bucket detection.
  - Detected bucket cycles published via MQTT to topic: mineos/edge/{excavator_id}/events
  - This service subscribes to MQTT, validates events, stores in ai_events table.
  - Volume estimate: V_total = N_buckets × V_avg_m3 (per excavator calibration)

State machine per excavator (on edge device):
  IDLE → DESCENDING → FILLING → LIFTING → DUMPING → IDLE
  Each DUMPING transition = 1 completed bucket cycle.

Realism note:
  Training a custom CV model from scratch in 3 months is NOT realistic.
  Recommendation: Fine-tune YOLOv8n on ~500 labeled bucket images (2-3 weeks).
  Pre-trained checkpoint on construction/mining equipment can be used as base.
  Accuracy target: >85% bucket detection (acceptable for volume estimation ±10%).

NOTE: All simulation data is marked is_simulation=True and must never be
      presented as real operational measurements.
"""
import asyncio
import json
import logging
import math
import random
import time
from datetime import datetime, timezone
from typing import Callable, Optional

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Volume estimation formula
#   V_total = N_buckets × V̄_bucket
#   where V̄_bucket is calibrated per excavator (default 2.3 m³)
# --------------------------------------------------------------------------- #
def estimate_volume(bucket_count: int, avg_bucket_m3: float = 2.3) -> float:
    """
    Estimated volume formula:
    V = N_buckets × V̄_bucket

    Args:
        bucket_count:  Number of completed bucket cycles.
        avg_bucket_m3: Average bucket volume in m³ (calibrated, default 2.3).

    Returns:
        Estimated total volume in m³.
    """
    return round(bucket_count * avg_bucket_m3, 2)


# --------------------------------------------------------------------------- #
# Edge event schema (received via MQTT or REST push from Jetson)
# --------------------------------------------------------------------------- #
class BucketEvent:
    """Parsed event from edge AI device."""
    def __init__(self, payload: dict):
        self.excavator_id    = payload.get("excavator_id")
        self.event_type      = payload.get("event_type", "bucket_complete")
        self.bucket_count    = int(payload.get("bucket_count", 1))
        self.confidence      = float(payload.get("confidence", 0.0))
        self.edge_timestamp  = payload.get("timestamp", datetime.now(timezone.utc).isoformat())
        self.is_simulation   = payload.get("is_simulation", True)
        self.raw             = json.dumps(payload)


# --------------------------------------------------------------------------- #
# MQTT subscriber (production)
# --------------------------------------------------------------------------- #
class MQTTEdgeSubscriber:
    """
    Subscribes to MQTT broker and calls handler for each bucket event.
    Offline buffering: paho-mqtt QoS=1 with persistent session ensures
    messages are re-delivered after reconnection.
    """

    def __init__(self, broker: str, port: int, topic_prefix: str,
                 on_event: Callable[[BucketEvent], None]):
        self.broker       = broker
        self.port         = port
        self.topic        = f"{topic_prefix}/+/events"  # wildcard for all excavators
        self.on_event     = on_event
        self._client      = None

    def start(self):
        try:
            import paho.mqtt.client as mqtt

            def on_connect(client, userdata, flags, rc, properties=None):
                if rc == 0:
                    client.subscribe(self.topic, qos=1)
                    logger.info("MQTT ulandi va obuna bo'ldi: %s", self.topic)
                else:
                    logger.error("MQTT ulanish xatosi kodi: %d", rc)

            def on_message(client, userdata, msg):
                try:
                    payload = json.loads(msg.payload.decode())
                    event = BucketEvent(payload)
                    self.on_event(event)
                except Exception as exc:
                    logger.error("MQTT xabar xatosi: %s", exc)

            self._client = mqtt.Client(client_id="mineos_server", clean_session=False)
            self._client.on_connect = on_connect
            self._client.on_message = on_message
            self._client.connect(self.broker, self.port, keepalive=60)
            self._client.loop_start()
        except ImportError:
            logger.error("paho-mqtt o'rnatilmagan")
            raise

    def stop(self):
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()


# --------------------------------------------------------------------------- #
# Simulation event generator — DEMO ONLY
# --------------------------------------------------------------------------- #
class SimulationEdgePublisher:
    """
    Generates synthetic bucket events for demo.
    IMPORTANT: is_simulation=True on all generated events.
    This must NEVER be presented as real AI measurement data.

    Assumption: Each excavator completes 4-8 buckets per minute at normal rate.
    """
    def __init__(self, excavator_ids: list[int], avg_bucket_m3: float = 2.3):
        self.excavator_ids = excavator_ids
        self.avg_bucket_m3 = avg_bucket_m3
        self._running = False

    async def run(self, on_event: Callable[[BucketEvent], None], interval_sec: float = 15.0):
        """Emit a bucket_complete event every interval_sec per excavator."""
        self._running = True
        logger.warning("AI SIMULYATSIYA REJIMI faol — bu real AI o'lchovi emas!")
        while self._running:
            for exc_id in self.excavator_ids:
                bucket_count = random.randint(1, 3)
                confidence   = random.uniform(0.78, 0.97)
                payload = {
                    "excavator_id": exc_id,
                    "event_type":   "bucket_complete",
                    "bucket_count": bucket_count,
                    "confidence":   round(confidence, 3),
                    "timestamp":    datetime.now(timezone.utc).isoformat(),
                    "is_simulation": True,   # Always True in simulation
                }
                event = BucketEvent(payload)
                on_event(event)
                await asyncio.sleep(0.1)
            await asyncio.sleep(interval_sec)

    def stop(self):
        self._running = False


# --------------------------------------------------------------------------- #
# Accumulator — per-excavator daily totals
# --------------------------------------------------------------------------- #
class ExcavatorAccumulator:
    """
    In-memory accumulator for real-time bucket counts per excavator.
    Persisted to DB periodically by AICounterService.
    """
    def __init__(self, excavator_id: int, avg_bucket_m3: float = 2.3):
        self.excavator_id  = excavator_id
        self.avg_bucket_m3 = avg_bucket_m3
        self.bucket_count  = 0
        self.idle_minutes  = 0.0
        self.last_event_at = time.time()
        self.is_simulation = True

    def add_event(self, event: BucketEvent):
        idle_elapsed = (time.time() - self.last_event_at) / 60.0
        if idle_elapsed > 5.0:  # IDLE_THRESHOLD_MINUTES = 5
            self.idle_minutes += idle_elapsed
        self.bucket_count  += event.bucket_count
        self.last_event_at  = time.time()
        self.is_simulation  = event.is_simulation

    @property
    def estimated_volume_m3(self) -> float:
        return estimate_volume(self.bucket_count, self.avg_bucket_m3)

    def to_dict(self) -> dict:
        return {
            "excavator_id":       self.excavator_id,
            "bucket_count":       self.bucket_count,
            "estimated_volume_m3": self.estimated_volume_m3,
            "idle_minutes":       round(self.idle_minutes, 1),
            "is_simulation":      self.is_simulation,
        }

    def reset(self):
        self.bucket_count = 0
        self.idle_minutes = 0.0


# --------------------------------------------------------------------------- #
# Public service facade
# --------------------------------------------------------------------------- #
class AICounterService:
    """
    High-level AI counter service used by FastAPI routes and reconciliation.
    Manages accumulators and MQTT/simulation event streams.
    """

    def __init__(self, excavator_configs: list[dict], simulation: bool = True):
        """
        Args:
            excavator_configs: List of dicts with {id, avg_bucket_m3}
            simulation:        If True, use synthetic data generator
        """
        self.simulation = simulation
        self.accumulators: dict[int, ExcavatorAccumulator] = {
            cfg["id"]: ExcavatorAccumulator(cfg["id"], cfg.get("avg_bucket_m3", 2.3))
            for cfg in excavator_configs
        }
        self._events: list[dict] = []  # In-memory event store (flush to DB periodically)

    def handle_event(self, event: BucketEvent):
        """Callback for MQTT subscriber or simulation publisher."""
        acc = self.accumulators.get(event.excavator_id)
        if acc is None:
            logger.warning("Noma'lum ekskavator ID: %s", event.excavator_id)
            return
        acc.add_event(event)
        self._events.append({
            "excavator_id":       event.excavator_id,
            "event_type":         event.event_type,
            "bucket_count":       event.bucket_count,
            "estimated_volume_m3": estimate_volume(event.bucket_count, acc.avg_bucket_m3),
            "confidence":         event.confidence,
            "recorded_at":        event.edge_timestamp,
            "is_simulation":      event.is_simulation,
            "raw_payload":        event.raw,
        })
        logger.debug("EX-%d: +%d kovsh, jami=%.1f m³",
                     event.excavator_id, event.bucket_count, acc.estimated_volume_m3)

    def get_summary(self) -> list[dict]:
        """Return current accumulator state for all excavators."""
        return [acc.to_dict() for acc in self.accumulators.values()]

    def flush_events(self) -> list[dict]:
        """Return and clear the in-memory event buffer for DB persistence."""
        events = self._events.copy()
        self._events.clear()
        return events

    def reset_daily(self):
        """Reset all accumulators (called at shift/day boundary)."""
        for acc in self.accumulators.values():
            acc.reset()
        logger.info("Barcha ekskavator hisoblagichlari sifirga tushirildi")
