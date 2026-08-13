"""
backend/app/services/weighbridge_service.py — Modul 01: Tarozi integratsiyasi.

Supports three modes (set via WEIGHBRIDGE_MODE env var):
  - modbus_tcp   : Mettler Toledo IND560 via Modbus TCP (production default)
  - serial       : RS-232/RS-485 via pyserial (legacy indicators)
  - simulation   : Synthetic data for demo/testing (SIMULATION_MODE=true)

NOTE: All data generated in simulation mode is clearly marked with
      is_simulation=True and must NEVER be presented as real operational data.
"""
import asyncio
import logging
import random
import re
import time
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Data container
# --------------------------------------------------------------------------- #
class WeighReading:
    """Immutable weighing result from the indicator."""
    def __init__(
        self,
        gross_kg: float,
        tare_kg: float,
        unit: str = "kg",
        stable: bool = True,
        timestamp: Optional[datetime] = None,
        is_simulation: bool = True,
    ):
        self.gross_kg     = gross_kg
        self.tare_kg      = tare_kg
        self.net_kg       = round(gross_kg - tare_kg, 1)
        self.unit         = unit
        self.stable       = stable
        self.timestamp    = timestamp or datetime.now(timezone.utc)
        self.is_simulation = is_simulation

    def to_dict(self) -> dict:
        return {
            "gross_kg":      self.gross_kg,
            "tare_kg":       self.tare_kg,
            "net_kg":        self.net_kg,
            "unit":          self.unit,
            "stable":        self.stable,
            "timestamp":     self.timestamp.isoformat(),
            "is_simulation": self.is_simulation,
        }


# --------------------------------------------------------------------------- #
# Modbus TCP driver (Mettler Toledo IND560 assumption)
# --------------------------------------------------------------------------- #
class ModbusTCPWeighbridgeDriver:
    """
    Reads gross weight from Modbus TCP register.
    Assumption: IND560 exposes weight at holding register 0x0001 (Int32, kg*10).
    Adjust REGISTER_MAP for your specific indicator model.
    """
    REGISTER_MAP = {
        "gross_weight": 1,   # Holding register address
        "status":       3,   # Bit 0 = stable
    }
    SCALE_FACTOR = 10.0  # Register value / SCALE_FACTOR = kg

    def __init__(self, host: str, port: int = 502, retries: int = 3):
        self.host    = host
        self.port    = port
        self.retries = retries
        self._client = None

    def connect(self):
        try:
            from pymodbus.client import ModbusTcpClient
            self._client = ModbusTcpClient(self.host, port=self.port, timeout=3)
            if not self._client.connect():
                raise ConnectionError(f"Modbus TCP ulanish xatosi: {self.host}:{self.port}")
            logger.info("Modbus TCP ulandi: %s:%d", self.host, self.port)
        except ImportError:
            logger.error("pymodbus o'rnatilmagan — pip install pymodbus")
            raise

    def read_weight(self, tare_kg: float, vehicle_plate: Optional[str] = None) -> WeighReading:
        for attempt in range(self.retries):
            try:
                result = self._client.read_holding_registers(
                    self.REGISTER_MAP["gross_weight"], count=2
                )
                if result.isError():
                    raise IOError("Modbus o'qish xatosi")
                raw = (result.registers[0] << 16) | result.registers[1]
                gross_kg = raw / self.SCALE_FACTOR

                status_reg = self._client.read_holding_registers(
                    self.REGISTER_MAP["status"], count=1
                )
                stable = bool(status_reg.registers[0] & 0x01)

                return WeighReading(gross_kg=gross_kg, tare_kg=tare_kg,
                                    stable=stable, is_simulation=False)
            except Exception as exc:
                logger.warning("Modbus urinish %d xato: %s", attempt + 1, exc)
                time.sleep(0.5 * (attempt + 1))
        raise IOError(f"Tarozi {self.retries} urinishdan so'ng javob bermadi")

    def disconnect(self):
        if self._client:
            self._client.close()


# --------------------------------------------------------------------------- #
# RS-232 / RS-485 serial driver
# --------------------------------------------------------------------------- #
class SerialWeighbridgeDriver:
    """
    Reads weight string from RS-232/RS-485 serial port.
    Expects ASCII line like: 'ST,GS,  +12345.0 kg\\r\\n' (Toledo format).
    Adjust PATTERN for your indicator's output format.
    """
    # Regex for Toledo-style output: ST=stable, GS=gross, weight in kg
    PATTERN = re.compile(r"(ST|US),GS,\s*([+-]?\d+\.?\d*)\s*(kg|t)")

    def __init__(self, port: str, baudrate: int = 9600, timeout: float = 2.0):
        self.port     = port
        self.baudrate = baudrate
        self.timeout  = timeout
        self._serial  = None

    def connect(self):
        import serial
        self._serial = serial.Serial(
            port=self.port, baudrate=self.baudrate,
            bytesize=serial.EIGHTBITS, parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE, timeout=self.timeout
        )
        logger.info("Serial ulandi: %s @ %d", self.port, self.baudrate)

    def read_weight(self, tare_kg: float, vehicle_plate: Optional[str] = None) -> WeighReading:
        for attempt in range(3):
            try:
                self._serial.write(b"S\r\n")  # Request stable weight
                line = self._serial.readline().decode("ascii", errors="ignore").strip()
                match = self.PATTERN.search(line)
                if not match:
                    raise ValueError(f"Noto'g'ri format: {line!r}")
                stable_flag, value_str, unit = match.groups()
                gross_kg = float(value_str)
                if unit == "t":
                    gross_kg *= 1000
                return WeighReading(gross_kg=gross_kg, tare_kg=tare_kg,
                                    stable=(stable_flag == "ST"), is_simulation=False)
            except Exception as exc:
                logger.warning("Serial urinish %d: %s", attempt + 1, exc)
                time.sleep(0.3)
        raise IOError("Serial tarozi javob bermadi")

    def disconnect(self):
        if self._serial and self._serial.is_open:
            self._serial.close()


# --------------------------------------------------------------------------- #
# Simulation driver — DEMO / TEST ONLY
# --------------------------------------------------------------------------- #
class SimulationWeighbridgeDriver:
    """
    Generates realistic synthetic weighing data.
    IMPORTANT: All readings have is_simulation=True.
    This data must NEVER be presented as real operational measurements.
    """
    # Assumption: typical coal truck payload 20-30 tonnes
    VEHICLE_TARES = {
        "10-A-001": 12500.0,
        "10-A-002": 13200.0,
        "10-A-003": 11800.0,
        "10-A-004": 12900.0,
        "10-A-005": 13100.0,
        "10-A-006": 12300.0,
    }

    def read_weight(self, tare_kg: float, vehicle_plate: Optional[str] = None) -> WeighReading:
        if vehicle_plate and vehicle_plate in self.VEHICLE_TARES:
            tare_kg = self.VEHICLE_TARES[vehicle_plate]
        payload_kg = random.uniform(18_000, 28_000)
        gross_kg = round(tare_kg + payload_kg, 1)
        return WeighReading(
            gross_kg=gross_kg, tare_kg=tare_kg,
            stable=True, is_simulation=True
        )


# --------------------------------------------------------------------------- #
# Ticket builder — creates immutable DB record
# --------------------------------------------------------------------------- #
class TicketBuilder:
    """
    Generates a human-readable ticket number and wraps a WeighReading
    into a dict ready to be inserted into weighbridge_tickets.

    Manipulation prevention:
      - Ticket number includes timestamp (YYMMDDHHmmss) to detect duplicates.
      - Same vehicle plate within DUPLICATE_WINDOW_SEC triggers a warning.
    """
    DUPLICATE_WINDOW_SEC = 120  # 2 minutes between same-vehicle weighings

    def __init__(self):
        self._recent: dict[str, float] = {}  # plate -> last weigh timestamp

    def _ticket_no(self, weighbridge_id: int) -> str:
        ts = datetime.now(timezone.utc).strftime("%y%m%d%H%M%S")
        return f"WB{weighbridge_id:02d}-{ts}"

    def build(
        self,
        reading: WeighReading,
        vehicle_id: int,
        operator_id: int,
        vehicle_plate: str,
        weighbridge_id: int = 1,
    ) -> dict:
        now = time.time()
        is_duplicate = False
        last = self._recent.get(vehicle_plate, 0)
        if now - last < self.DUPLICATE_WINDOW_SEC:
            logger.warning("Takroriy tortish aniqlandi: %s (%.0fs avval)", vehicle_plate, now - last)
            is_duplicate = True
        self._recent[vehicle_plate] = now

        return {
            "ticket_no":     self._ticket_no(weighbridge_id),
            "vehicle_id":    vehicle_id,
            "operator_id":   operator_id,
            "weighbridge_id": weighbridge_id,
            "tare_kg":       reading.tare_kg,
            "brutto_kg":     reading.gross_kg,
            "netto_kg":      reading.net_kg,
            "weighed_at":    reading.timestamp.isoformat(),
            "is_simulation": reading.is_simulation,
            "status":        "check" if is_duplicate else "ok",
            "notes":         "Takroriy tortish!" if is_duplicate else None,
        }


# --------------------------------------------------------------------------- #
# Public service facade
# --------------------------------------------------------------------------- #
class WeighbridgeService:
    """High-level service used by FastAPI routes."""

    def __init__(self, mode: str = "simulation"):
        self.mode = mode
        self.ticket_builder = TicketBuilder()

        if mode == "modbus_tcp":
            from ..core.config import settings
            self._driver = ModbusTCPWeighbridgeDriver(
                settings.WEIGHBRIDGE_MODBUS_HOST, settings.WEIGHBRIDGE_MODBUS_PORT
            )
        elif mode == "serial":
            from ..core.config import settings
            self._driver = SerialWeighbridgeDriver(
                settings.WEIGHBRIDGE_PORT, settings.WEIGHBRIDGE_BAUDRATE
            )
        else:
            logger.warning("SIMULATION MODE faol — real tarozi ma'lumotlari emas!")
            self._driver = SimulationWeighbridgeDriver()

    def get_reading(self, tare_kg: float, vehicle_plate: str = "") -> WeighReading:
        return self._driver.read_weight(tare_kg, vehicle_plate)

    def create_ticket(
        self,
        vehicle_id: int,
        operator_id: int,
        vehicle_plate: str,
        tare_kg: float,
        weighbridge_id: int = 1,
    ) -> dict:
        reading = self.get_reading(tare_kg, vehicle_plate)
        return self.ticket_builder.build(
            reading, vehicle_id, operator_id, vehicle_plate, weighbridge_id
        )
