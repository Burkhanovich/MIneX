"""
data_simulation/synthetic_generator.py — Synthetic data generation for Dispatcher AI.
Used during the 3-month MVP phase before hardware is installed.
Generates:
1. Simulated Weighbridge Tickets
2. Simulated AI Bucket counts
3. Simulated GPS coordinates (Truck trips)
"""
import time
import random
import json
import logging
from datetime import datetime, timezone
import requests

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

API_URL = "http://localhost:8000/api/v1"

def simulate_bucket_counts():
    """Simulates the edge AI bucket counts."""
    event = {
        "excavator_id": random.randint(1, 3),
        "event_type": "bucket_complete",
        "bucket_count": 1,
        "confidence": round(random.uniform(0.85, 0.99), 2),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "is_simulation": True
    }
    logger.info("Generated AI Event: %s", json.dumps(event))
    # In a real setup, this would be published via MQTT. 
    # Here we just log it as a simulation heartbeat.
    
def simulate_weighbridge_ticket():
    """Simulates a truck crossing the weighbridge."""
    vehicle_id = random.randint(1, 6)
    ticket_payload = {
        "vehicle_id": vehicle_id,
        "weighbridge_id": 1
    }
    try:
        # Requires valid auth token in reality, skipping real HTTP post for this dummy script
        logger.info("Generated Weighbridge Ticket for Vehicle %d", vehicle_id)
    except Exception as e:
        logger.error("Failed to generate ticket: %s", e)

if __name__ == "__main__":
    logger.info("Starting Synthetic Data Generator...")
    try:
        while True:
            # Simulate a bucket every 15-30 seconds
            time.sleep(random.randint(15, 30))
            simulate_bucket_counts()
            
            # Simulate a truck weigh-in every 2-5 minutes
            if random.random() < 0.2:
                simulate_weighbridge_ticket()
    except KeyboardInterrupt:
        logger.info("Synthetic Data Generator stopped.")
