"""
Message Schema Registry Loader and Validator
Handles loading and validation of all workshop bus messages
"""

import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional
from jsonschema import validate, ValidationError, Draft7Validator

log = logging.getLogger("bus.schema")


class SchemaRegistry:
    """Manages message schemas and validates against them"""

    def __init__(self, schema_file: str):
        """
        Load schema registry from YAML file

        Args:
            schema_file: Path to workshop_schema.yaml
        """
        self.schema_file = Path(schema_file)
        self.schemas: Dict[str, Dict[str, Any]] = {}
        self.producers: Dict[str, str] = {}  # message_type -> producer
        self.consumers: Dict[str, list] = {}  # message_type -> [consumers]

        self._load_schema()

    def _load_schema(self):
        """Load and parse YAML schema file"""
        try:
            import yaml
            with open(self.schema_file, 'r') as f:
                data = yaml.safe_load(f)

            if not data or 'messages' not in data:
                raise ValueError("Schema file must contain 'messages' key")

            for message_type, msg_config in data['messages'].items():
                if 'schema' not in msg_config:
                    raise ValueError(f"Message {message_type} missing 'schema' key")

                self.schemas[message_type] = msg_config['schema']
                self.producers[message_type] = msg_config.get('producer', 'unknown')
                self.consumers[message_type] = msg_config.get('consumers', [])

                log.info(f"Loaded schema: {message_type} (producer: {self.producers[message_type]})")

        except FileNotFoundError:
            log.error(f"Schema file not found: {self.schema_file}")
            raise
        except Exception as e:
            log.error(f"Failed to load schema: {e}")
            raise

    def validate(self, message_type: str, payload: Any) -> tuple[bool, Optional[str]]:
        """
        Validate a message against its schema

        Args:
            message_type: Type of message (e.g., "workshop.sensors.kinect.gesture")
            payload: Message payload to validate

        Returns:
            (is_valid, error_message)
        """
        if message_type not in self.schemas:
            error = f"Unknown message type: {message_type}"
            log.warning(error)
            return False, error

        try:
            schema = self.schemas[message_type]
            validate(instance=payload, schema=schema)
            return True, None
        except ValidationError as e:
            error = f"Validation error for {message_type}: {e.message}"
            log.warning(error)
            return False, error
        except Exception as e:
            error = f"Validation exception for {message_type}: {e}"
            log.error(error)
            return False, error

    def get_consumers(self, message_type: str) -> list:
        """Get list of consumers for a message type"""
        return self.consumers.get(message_type, [])

    def get_producer(self, message_type: str) -> str:
        """Get producer for a message type"""
        return self.producers.get(message_type, 'unknown')

    def list_messages(self) -> list:
        """List all registered message types"""
        return list(self.schemas.keys())
