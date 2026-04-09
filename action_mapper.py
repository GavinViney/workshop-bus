"""
Action Mapper - Maps gesture events to configured actions
Decouples gesture detection from action execution
Supports HTTP, MQTT, IR, and Vessel skill actions
"""

import json
import logging
import time
import threading
from typing import Dict, Any, Optional, List
from pathlib import Path

import paho.mqtt.client as mqtt
import yaml
import requests

log = logging.getLogger("action-mapper")

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(name)s - %(levelname)s: %(message)s"
)


class ActionConfig:
    """Configuration for action mapper"""

    def __init__(self, config_file: str = "action_config.yaml"):
        self.config_file = Path(config_file)
        self.rules: List[Dict[str, Any]] = []
        self._load_config()

    def _load_config(self):
        """Load action rules from YAML"""
        try:
            with open(self.config_file, 'r') as f:
                config = yaml.safe_load(f)

            if not config or 'rules' not in config:
                log.warning("No rules found in config")
                return

            self.rules = config['rules']
            log.info(f"Loaded {len(self.rules)} action rules")

            for i, rule in enumerate(self.rules):
                source = rule.get('source', '?')
                condition = rule.get('condition', {}).get('gesture', '?')
                actions_count = len(rule.get('actions', []))
                log.info(f"  Rule {i+1}: {source} | gesture={condition} | {actions_count} actions")

        except FileNotFoundError:
            log.error(f"Config file not found: {self.config_file}")
            raise


class ActionExecutor:
    """Executes configured actions"""

    def __init__(self, mqtt_client: mqtt.Client):
        self.mqtt_client = mqtt_client
        self.http_session = requests.Session()
        self.http_session.timeout = 5

    def execute(self, action: Dict[str, Any]) -> bool:
        """
        Execute an action

        Args:
            action: Action configuration dict

        Returns:
            True if successful, False otherwise
        """
        action_type = action.get('type')

        if action_type == 'http':
            return self._execute_http(action)
        elif action_type == 'mqtt':
            return self._execute_mqtt(action)
        elif action_type == 'ir-command':
            return self._execute_ir(action)
        elif action_type == 'vessel-skill':
            return self._execute_vessel_skill(action)
        else:
            log.warning(f"Unknown action type: {action_type}")
            return False

    def _execute_http(self, action: Dict[str, Any]) -> bool:
        """Execute HTTP action"""
        try:
            endpoint = action.get('endpoint')
            payload = action.get('payload', {})
            method = action.get('method', 'POST').upper()

            if not endpoint:
                log.error("HTTP action missing 'endpoint'")
                return False

            if method == 'POST':
                response = self.http_session.post(endpoint, json=payload)
            elif method == 'GET':
                response = self.http_session.get(endpoint, params=payload)
            else:
                log.error(f"Unsupported HTTP method: {method}")
                return False

            if response.status_code < 400:
                log.info(f"HTTP {method} {endpoint} → {response.status_code}")
                return True
            else:
                log.warning(f"HTTP {method} {endpoint} → {response.status_code}: {response.text}")
                return False

        except requests.Timeout:
            log.error(f"HTTP request timeout: {action.get('endpoint')}")
            return False
        except Exception as e:
            log.error(f"HTTP action error: {e}")
            return False

    def _execute_mqtt(self, action: Dict[str, Any]) -> bool:
        """Execute MQTT action"""
        try:
            topic = action.get('topic')
            payload = action.get('payload', {})

            if not topic:
                log.error("MQTT action missing 'topic'")
                return False

            json_payload = json.dumps(payload)
            result = self.mqtt_client.publish(topic, json_payload)

            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                log.info(f"MQTT published to {topic}")
                return True
            else:
                log.error(f"MQTT publish failed: {result.rc}")
                return False

        except Exception as e:
            log.error(f"MQTT action error: {e}")
            return False

    def _execute_ir(self, action: Dict[str, Any]) -> bool:
        """Execute IR command"""
        try:
            device = action.get('device')
            command = action.get('command')

            if not device or not command:
                log.error("IR action missing 'device' or 'command'")
                return False

            # Publish to IR command topic
            ir_payload = {
                'device': device,
                'command': command,
                'repeat': action.get('repeat', 1),
                'timestamp': int(time.time() * 1000)
            }

            topic = "workshop/ir/command"
            json_payload = json.dumps(ir_payload)
            result = self.mqtt_client.publish(topic, json_payload)

            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                log.info(f"IR command queued: {device} → {command}")
                return True
            else:
                log.error(f"IR publish failed: {result.rc}")
                return False

        except Exception as e:
            log.error(f"IR action error: {e}")
            return False

    def _execute_vessel_skill(self, action: Dict[str, Any]) -> bool:
        """Trigger Vessel skill via MQTT"""
        try:
            skill = action.get('skill')
            intent = action.get('intent', skill)

            if not skill:
                log.error("Vessel skill action missing 'skill'")
                return False

            # Publish to Vessel command topic
            vessel_payload = {
                'skill': skill,
                'intent': intent,
                'parameters': action.get('parameters', {}),
                'timestamp': int(time.time() * 1000)
            }

            topic = "vessel/commands"
            json_payload = json.dumps(vessel_payload)
            result = self.mqtt_client.publish(topic, json_payload)

            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                log.info(f"Vessel skill triggered: {skill}")
                return True
            else:
                log.error(f"Vessel publish failed: {result.rc}")
                return False

        except Exception as e:
            log.error(f"Vessel skill error: {e}")
            return False


class ActionMapper:
    """Maps gesture events to actions"""

    def __init__(self, config: ActionConfig, mqtt_broker: str = "localhost", mqtt_port: int = 1883):
        self.config = config
        self.mqtt_broker = mqtt_broker
        self.mqtt_port = mqtt_port

        self.mqtt_client = None
        self.executor = None
        self._running = False

        self._init_mqtt()

    def _init_mqtt(self):
        """Initialize MQTT client"""
        self.mqtt_client = mqtt.Client()
        self.mqtt_client.on_connect = self._on_mqtt_connect
        self.mqtt_client.on_message = self._on_mqtt_message

        try:
            self.mqtt_client.connect(self.mqtt_broker, self.mqtt_port, 60)
            log.info(f"MQTT configured for {self.mqtt_broker}:{self.mqtt_port}")
        except Exception as e:
            log.error(f"Failed to connect to MQTT: {e}")
            raise

        self.executor = ActionExecutor(self.mqtt_client)

    def _on_mqtt_connect(self, client, userdata, flags, rc):
        """Called when MQTT connected"""
        if rc == 0:
            log.info("MQTT connected")
            # Subscribe to gesture events
            client.subscribe("workshop/sensors/kinect/gesture")
            log.info("Subscribed to workshop/sensors/kinect/gesture")
        else:
            log.error(f"MQTT connection failed: {rc}")

    def _on_mqtt_message(self, client, userdata, msg):
        """Called when MQTT message received"""
        try:
            if msg.topic == "workshop/sensors/kinect/gesture":
                payload = json.loads(msg.payload.decode())
                self._handle_gesture_event(payload)
        except json.JSONDecodeError:
            log.warning(f"Invalid JSON: {msg.payload}")
        except Exception as e:
            log.error(f"Error handling MQTT message: {e}")

    def _handle_gesture_event(self, gesture_payload: Dict[str, Any]):
        """
        Handle incoming gesture event, match against rules, execute actions

        Args:
            gesture_payload: Gesture event payload from Kinect
        """
        gesture = gesture_payload.get('gesture')
        confidence = gesture_payload.get('confidence', 0)

        log.info(f"Gesture event: {gesture} (confidence: {confidence:.2f})")

        # Match rules
        for rule in self.config.rules:
            source = rule.get('source')
            if source != 'workshop.sensors.kinect.gesture':
                continue

            condition = rule.get('condition', {})

            # Check gesture type
            if condition.get('gesture') != gesture:
                continue

            # Check confidence threshold
            conf_min = condition.get('confidence_min', 0.0)
            if confidence < conf_min:
                log.debug(f"Gesture {gesture} below confidence threshold ({confidence} < {conf_min})")
                continue

            # Execute actions
            actions = rule.get('actions', [])
            log.info(f"Matched rule with {len(actions)} action(s)")

            for action in actions:
                success = self.executor.execute(action)
                action_type = action.get('type', 'unknown')
                target = action.get('endpoint') or action.get('topic') or action.get('device') or action.get('skill')
                log.info(f"  Action {action_type} → {target}: {'✓' if success else '✗'}")

    def start(self):
        """Start the action mapper"""
        try:
            log.info("Starting Action Mapper...")
            self._running = True

            self.mqtt_client.loop_start()
            log.info("MQTT loop started")

            log.info("Action Mapper started successfully")
            log.info("Waiting for gesture events...")

            # Keep running
            while self._running:
                time.sleep(1)

        except KeyboardInterrupt:
            log.info("Keyboard interrupt")
            self.stop()
        except Exception as e:
            log.error(f"Fatal error: {e}")
            raise

    def stop(self):
        """Stop the action mapper"""
        log.info("Stopping Action Mapper...")
        self._running = False
        if self.mqtt_client:
            self.mqtt_client.loop_stop()
        log.info("Action Mapper stopped")


def main():
    """Main entry point"""
    config = ActionConfig("action_config.yaml")
    mapper = ActionMapper(config)
    mapper.start()


if __name__ == "__main__":
    main()
