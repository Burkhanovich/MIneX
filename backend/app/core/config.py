"""
app/core/config.py — Application settings loaded from environment variables.
All values can be overridden via .env file.
"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    APP_NAME: str = "Dispatcher AI"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    SIMULATION_MODE: bool = True  # Always True until real hardware connected

    # Database
    DATABASE_URL: str = "postgresql://mineos:password@localhost:5432/mineos_db"
    REDIS_URL: str = "redis://localhost:6379/0"

    # Security
    SECRET_KEY: str = "change-me-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    # Weighbridge
    WEIGHBRIDGE_PORT: str = "/dev/ttyUSB0"
    WEIGHBRIDGE_BAUDRATE: int = 9600
    WEIGHBRIDGE_MODBUS_HOST: str = "192.168.1.100"
    WEIGHBRIDGE_MODBUS_PORT: int = 502
    WEIGHBRIDGE_MODE: str = "modbus_tcp"  # serial | modbus_tcp | simulation

    # GPS
    GPS_RECEIVER_HOST: str = "0.0.0.0"
    GPS_RECEIVER_PORT: int = 20332

    # MQTT
    MQTT_BROKER: str = "localhost"
    MQTT_PORT: int = 1883
    MQTT_TOPIC_PREFIX: str = "mineos/edge"

    # Notifications
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""

    # Business Rules
    RECONCILIATION_THRESHOLD_PCT: float = 5.0
    AVG_BUCKET_VOLUME_M3: float = 2.3   # Assumption: calibrated per excavator
    IDLE_THRESHOLD_MINUTES: int = 5
    GEOFENCE_ALERT_DELAY_SEC: int = 30

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
