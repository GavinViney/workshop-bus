"""
Workshop Message Bus - MQTT-based pub/sub with schema validation and state store
Provides decoupled communication backbone for all workshop services
"""

import json
import logging
import threading
import time
from pathlib import Path
from typing import Callable, Optional, Dict, Any
from queue import Queue
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
import yaml
import paho.mqtt.client as mqtt

from schema_loader import SchemaRegistry

log = logging.getLogger("bus")


class BusConfig:
    """Configuration holder for the bus"""

    def __init__(self, config_file: str = "config.yaml"):
        with open(config_file, 'r') as f:
            config = yaml.safe_load(f)

        self.mqtt_broker = config['mqtt']['broker']
        self.mqtt_port = config['mqtt']['port']
        self.mqtt_keepalive = config['mqtt']['keepalive']

        self.state_retention_ms = config['bus']['state_retention_ms']
        self.max_queue_size = config['bus']['max_queue_size']
        self.thread_pool_size = config['bus']['thread_pool_size']

        self.schema_file = config['schema']['file']
        self.validate_strict = config['schema']['validate_strict']

        self.http_host = config['http']['host']
        self.http_port = config['http']['port']
        self.enable_state_endpoint = config['http']['enable_state_endpoint']

        # Setup logging
        logging.basicConfig(
            level=getattr(logging, config['logging']['level']),
            format=config['logging']['format']
        )


class WorkshopBus:
    """Central message bus for workshop services"""

    def __init__(self, config: BusConfig):
        self.config = config
        self.schema = SchemaRegistry(config.schema_file)

        # State store: {message_type: (payload, timestamp)}
        self._state: Dict[str, tuple[Any, float]] = {}
        self._state_lock = threading.Lock()

        # Subscribers: {pattern: [callbacks]}
        self._subscribers: Dict[str, list] = {}
        self._subscribers_lock = threading.Lock()

        # Event queue for async delivery
        self._event_queue: Queue = Queue(maxsize=config.max_queue_size)

        # MQTT client
        self.mqtt_client = None
        self._setup_mqtt()

        # Background delivery threads
        self._delivery_threads = []
        self._running = True

    def _setup_mqtt(self):
        """Initialize MQTT client"""
        self.mqtt_client = mqtt.Client()
        self.mqtt_client.on_connect = self._on_mqtt_connect
        self.mqtt_client.on_message = self._on_mqtt_message
        self.mqtt_client.on_disconnect = self._on_mqtt_disconnect

        try:
            self.mqtt_client.connect(self.config.mqtt_broker, self.config.mqtt_port, self.config.mqtt_keepalive)
            log.info(f"MQTT connecting to {self.config.mqtt_broker}:{self.config.mqtt_port}")
        except Exception as e:
            log.error(f"Failed to connect to MQTT broker: {e}")
            raise

    def _on_mqtt_connect(self, client, userdata, flags, rc):
        """Called when connected to MQTT broker"""
        if rc == 0:
            log.info("MQTT connected successfully")
            # Subscribe to all workshop bus topics
            client.subscribe("workshop/#")
            log.debug("Subscribed to workshop/# topics")
        else:
            log.error(f"MQTT connection failed with code {rc}")

    def _on_mqtt_message(self, client, userdata, msg):
        """Called when MQTT message received"""
        try:
            # Parse topic: workshop/category/source/message_type
            parts = msg.topic.split('/')
            log.debug(f"MQTT message received on topic: {msg.topic}, parts: {parts}")
            if len(parts) < 4 or parts[0] != 'workshop':
                log.debug(f"Topic rejected: len={len(parts)}, first={parts[0] if parts else 'none'}")
                return

            message_type = f"{'.'.join(parts)}"  # Reconstruct full message type with workshop prefix
            log.debug(f"Parsed message type: {message_type}")
            payload = json.loads(msg.payload.decode())

            # Process the message internally
            self._process_message(message_type, payload)
        except json.JSONDecodeError:
            log.warning(f"Invalid JSON in MQTT message: {msg.payload}")
        except Exception as e:
            log.error(f"Error processing MQTT message: {e}")

    def _on_mqtt_disconnect(self, client, userdata, rc):
        """Called when disconnected from MQTT"""
        if rc != 0:
            log.warning(f"Unexpected MQTT disconnection: {rc}")
        else:
            log.info("MQTT disconnected")

    def _process_message(self, message_type: str, payload: Any):
        """
        Process a received message: validate, store state, queue for delivery

        Args:
            message_type: Message type (e.g., "workshop.sensors.kinect.gesture")
            payload: Message payload
        """
        # Validate
        is_valid, error = self.schema.validate(message_type, payload)
        if not is_valid:
            if self.config.validate_strict:
                log.error(f"Strict validation failed: {error}")
                return
            else:
                log.warning(f"Validation warning: {error}")

        # Update state store
        with self._state_lock:
            self._state[message_type] = (payload, time.time())

        # Queue for delivery to subscribers
        try:
            self._event_queue.put((message_type, payload), block=False)
        except Exception as e:
            log.warning(f"Event queue full, dropping message: {e}")

    def publish(self, message_type: str, payload: Any) -> bool:
        """
        Publish a message to the bus

        Args:
            message_type: Message type (e.g., "workshop.sensors.kinect.gesture")
            payload: Message payload (dict)

        Returns:
            True if published successfully, False otherwise
        """
        # Validate
        is_valid, error = self.schema.validate(message_type, payload)
        if not is_valid:
            log.error(f"Publication validation failed: {error}")
            return False

        # Convert to MQTT topic format
        # workshop.sensors.kinect.gesture -> workshop/sensors/kinect/gesture
        topic = f"workshop/{message_type.replace('.', '/')}"

        try:
            # Publish to MQTT
            json_payload = json.dumps(payload)
            result = self.mqtt_client.publish(topic, json_payload)
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                log.debug(f"Published to {topic}")
                # Also process locally
                self._process_message(message_type, payload)
                return True
            else:
                log.error(f"MQTT publish failed: {result.rc}")
                return False
        except Exception as e:
            log.error(f"Publish error: {e}")
            return False

    def subscribe(self, pattern: str, callback: Callable):
        """
        Subscribe to messages matching a pattern

        Args:
            pattern: Topic pattern (e.g., "workshop.sensors.kinect.*")
            callback: Function(message_type, payload) called on each message
        """
        with self._subscribers_lock:
            if pattern not in self._subscribers:
                self._subscribers[pattern] = []
            self._subscribers[pattern].append(callback)

        log.info(f"Subscriber added for pattern: {pattern}")

    def _match_pattern(self, pattern: str, message_type: str) -> bool:
        """Check if message_type matches subscription pattern"""
        # Simple wildcard matching: "workshop.sensors.*" matches "workshop.sensors.kinect.gesture"
        parts_pattern = pattern.split('.')
        parts_type = message_type.split('.')

        for i, part in enumerate(parts_pattern):
            if i >= len(parts_type):
                return False
            if part != '*' and part != parts_type[i]:
                return False

        return True

    def _delivery_worker(self):
        """Background thread that delivers queued events to subscribers"""
        while self._running:
            try:
                message_type, payload = self._event_queue.get(timeout=1)

                with self._subscribers_lock:
                    for pattern, callbacks in self._subscribers.items():
                        if self._match_pattern(pattern, message_type):
                            for callback in callbacks:
                                try:
                                    callback(message_type, payload)
                                except Exception as e:
                                    log.error(f"Callback error for {pattern}: {e}")
            except:
                # Timeout, continue
                pass

    def get_latest(self, message_type: str) -> Optional[Any]:
        """
        Get the latest state for a message type

        Args:
            message_type: Message type to query

        Returns:
            Latest payload, or None if not available
        """
        with self._state_lock:
            if message_type in self._state:
                payload, timestamp = self._state[message_type]
                age_ms = (time.time() - timestamp) * 1000
                if age_ms < self.config.state_retention_ms:
                    return payload
        return None

    def get_all_state(self) -> Dict[str, Any]:
        """Get all current state"""
        with self._state_lock:
            result = {}
            current_time = time.time()
            for msg_type, (payload, timestamp) in self._state.items():
                age_ms = (current_time - timestamp) * 1000
                if age_ms < self.config.state_retention_ms:
                    result[msg_type] = payload
            return result

    def start(self):
        """Start the bus (MQTT loop + delivery threads)"""
        log.info("Starting Workshop Bus...")

        # Start MQTT loop
        self.mqtt_client.loop_start()

        # Start delivery threads
        for i in range(self.config.thread_pool_size):
            thread = threading.Thread(target=self._delivery_worker, daemon=True)
            thread.start()
            self._delivery_threads.append(thread)
            log.info(f"Started delivery worker {i + 1}")

        log.info("Workshop Bus started")

    def stop(self):
        """Stop the bus cleanly"""
        log.info("Stopping Workshop Bus...")
        self._running = False
        self.mqtt_client.loop_stop()
        time.sleep(0.5)
        log.info("Workshop Bus stopped")


# HTTP Request Handler for state queries
class BusHTTPHandler(BaseHTTPRequestHandler):
    """HTTP endpoint for querying bus state"""

    bus: WorkshopBus = None  # Set after bus is created

    def do_GET(self):
        """Handle GET requests"""
        parsed = urlparse(self.path)
        path = parsed.path

        if path == '/health':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok"}).encode())

        elif path.startswith('/state/'):
            message_type = path[7:]  # Remove '/state/'
            payload = self.bus.get_latest(message_type)
            if payload is not None:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"message_type": message_type, "payload": payload}).encode())
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"error": "Message type not found"}).encode())

        elif path == '/state':
            all_state = self.bus.get_all_state()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(all_state).encode())

        elif path == '/schema':
            messages = self.bus.schema.list_messages()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"messages": messages}).encode())

        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        """Suppress default logging"""
        pass


def main():
    """Start the Workshop Bus"""
    try:
        config = BusConfig("config.yaml")
        bus = WorkshopBus(config)
        BusHTTPHandler.bus = bus

        # Start HTTP server in background thread
        if config.enable_state_endpoint:
            http_server = HTTPServer((config.http_host, config.http_port), BusHTTPHandler)
            http_thread = threading.Thread(target=http_server.serve_forever, daemon=True)
            http_thread.start()
            log.info(f"HTTP endpoint available at http://{config.http_host}:{config.http_port}")

        # Start bus
        bus.start()

        # Keep running
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        log.info("Keyboard interrupt")
        bus.stop()
    except Exception as e:
        log.error(f"Fatal error: {e}")
        raise


if __name__ == "__main__":
    main()
