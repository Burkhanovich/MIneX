"""
edge/ai_inference/edge_publisher.py — MQTT Publisher for Edge Devices.

Publishes bucket events from the BucketDetector to the central server.
Features offline buffering if network drops (using paho-mqtt persistent queues).
"""
import json
import logging
import time

logger = logging.getLogger(__name__)

class EdgePublisher:
    def __init__(self, broker: str, port: int, excavator_id: int):
        self.broker = broker
        self.port = port
        self.excavator_id = excavator_id
        self.topic = f"mineos/edge/{excavator_id}/events"
        self.client = None

    def connect(self):
        try:
            import paho.mqtt.client as mqtt
            # QoS=1 and clean_session=False ensures delivery even after disconnects
            self.client = mqtt.Client(client_id=f"edge_ex_{self.excavator_id}", clean_session=False)
            self.client.connect(self.broker, self.port, keepalive=60)
            self.client.loop_start()
            logger.info("Edge Publisher connected to MQTT: %s:%d", self.broker, self.port)
        except ImportError:
            logger.error("paho-mqtt is not installed on edge device.")

    def publish_event(self, event_dict: dict):
        if self.client:
            payload = json.dumps(event_dict)
            info = self.client.publish(self.topic, payload, qos=1)
            # info.wait_for_publish() can be used to ensure delivery
            logger.debug("Published event: %s", payload)
        else:
            logger.warning("Cannot publish, MQTT client not connected.")

    def disconnect(self):
        if self.client:
            self.client.loop_stop()
            self.client.disconnect()
