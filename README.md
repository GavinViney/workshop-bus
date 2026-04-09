# Workshop Data Bus

A decentralized, always-synchronized message bus for the Indigo-Nx workshop ecosystem. Services (Kinect sensor hub, ViewShift, WLED, Vessel, future physical nodes) publish normalized events to this bus and subscribe to data they need. **No hardcoded triggers/actions**—all mappings are configuration-driven.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│         Workshop Message Bus (MQTT)                      │
│  (topic: workshop/{category}/{source}/{type})            │
└─────────┬────────────┬──────────┬──────────┬─────────────┘
          │            │          │          │
    ┌─────▼───┐  ┌─────▼──┐  ┌───▼──┐  ┌───▼──────┐
    │ Kinect  │  │Message │  │State │  │Action    │
    │Hub      │  │Schema  │  │Store │  │Mapper    │
    │         │  │Reg.    │  │      │  │(Config)  │
    └─────────┘  └────────┘  └──────┘  └──────────┘
          │
    ┌─────┴──────┬────────────┬──────────┬────────────┐
    │            │            │          │            │
┌───▼──┐  ┌──────▼──┐  ┌────▼──┐  ┌───▼────┐  ┌───▼──┐
│Vessel│  │ViewShift│  │WLED   │  │IRNode  │  │Custom│
│Hub   │  │         │  │Ctrl   │  │(ESP32) │  │Apps  │
└──────┘  └─────────┘  └───────┘  └────────┘  └──────┘
```

## Components

### 1. Workshop Bus Core (`bus.py`)

MQTT-based pub/sub with schema validation and state store.

**APIs:**
- `bus.publish(message_type, payload)` — validates and publishes to MQTT
- `bus.subscribe(pattern, callback)` — async event delivery with wildcard patterns
- `bus.get_latest(message_type)` — query current state (in-memory)
- HTTP endpoints:
  - `GET /health` — health check
  - `GET /state` — all current state
  - `GET /state/{type}` — specific message state
  - `GET /schema` — list registered message types

**Features:**
- MQTT transport (localhost:1883 by default)
- JSON Schema validation (strict or warning mode)
- State retention with timestamps
- Thread-safe, non-blocking delivery
- Background worker threads for async callbacks

### 2. Message Schema Registry (`workshop_schema.yaml`)

Single source of truth for all message types. Defines structure, producer, consumers.

**Examples:**
- `workshop.sensors.kinect.gesture` — hand raised/lowered/pointing
- `workshop.sensors.kinect.skeleton` — 3D joint positions (30 FPS)
- `workshop.display.scene_active` — scene activation notification
- `workshop.input.gesture.action` — mapped gesture → action
- `workshop.ir.command` — IR blaster commands
- `workshop.voice.command` — voice-recognized intents
- `workshop.lights.wled.state` — lighting state
- And more...

### 3. Kinect v1 Sensor Hub (`kinect-hub/`)

Polls Kinect v1 (Xbox 360 Kinect) at 30 FPS, publishes skeleton and gesture data.

**Publishes:**
- `workshop.sensors.kinect.skeleton` — every frame (optional, config: `publish_skeleton`)
- `workshop.sensors.kinect.gesture` — on detection (hand_raised, hand_lowered, pointing)
- `workshop.sensors.kinect.confidence` — periodic health/quality metrics

**Features:**
- libfreenect Python bindings for low-level access
- Gesture detection with configurable thresholds
- Per-joint confidence scoring
- 1-second cooldown on gesture repeats (prevents spam)

### 4. Action Mapper (`action_mapper.py`)

Listens to bus for gesture events, applies action rules from config.

**Philosophy:** Decouples gesture detection from action execution. Edit `action_config.yaml` to change behavior—no code changes.

**Supports:**
- HTTP POST to endpoints (e.g., ViewShift `/scene/activate`)
- MQTT publish to topics (e.g., WLED commands)
- IR commands (published to `workshop/ir/command`)
- Vessel skill triggers (published to `vessel/commands`)

**Example rule:**
```yaml
- source: "workshop.sensors.kinect.gesture"
  condition:
    gesture: "hand_raised"
    confidence_min: 0.8
  actions:
    - type: http
      endpoint: "http://localhost:8000/scene/activate"
      payload: {scene: "focus"}
    - type: mqtt
      topic: "workshop/lights/wled/command"
      payload: {action: "set_scene", scene: "focus"}
```

## Getting Started

### Prerequisites

- Python 3.9+
- MQTT broker running locally on port 1883 (e.g., Mosquitto)
  - **If you're using Vessel:** Vessel's MQTT broker is already running. Bus will connect to it.
- libfreenect Python bindings (for Kinect hub only)

### Installation

1. **Install Workshop Bus:**
   ```bash
   cd D:/indigoNx/workshop-bus
   pip install -r requirements.txt
   ```

2. **Install Kinect Hub:**
   ```bash
   cd D:/indigoNx/kinect-hub
   pip install -r requirements.txt
   ```

3. **Verify MQTT broker is running:**
   ```bash
   # If Vessel is running, broker is already up
   # Or start Mosquitto:
   mosquitto -p 1883
   ```

### Running the Bus (MVP)

**Terminal 1 - Workshop Bus:**
```bash
cd D:/indigoNx/workshop-bus
python bus.py
```

Expected output:
```
[14:32:15] bus.schema - INFO: Loaded schema: workshop.sensors.kinect.gesture
[14:32:15] bus.schema - INFO: Loaded schema: workshop.display.scene_active
...
[14:32:16] bus - INFO: MQTT connecting to localhost:1883
[14:32:16] bus - INFO: MQTT connected successfully
[14:32:16] bus - INFO: Starting Workshop Bus...
[14:32:16] bus - INFO: Started delivery worker 1-4
[14:32:16] bus - INFO: Workshop Bus started
[14:32:16] bus - INFO: HTTP endpoint available at http://localhost:8000
```

**Terminal 2 - Kinect Hub:**
```bash
cd D:/indigoNx/kinect-hub
python kinect_hub.py
```

Expected output:
```
[14:32:20] kinect-hub - INFO: Loaded config: config.yaml
[14:32:20] kinect-hub - INFO: Poll rate: 30 Hz
[14:32:20] kinect-hub - INFO: MQTT client configured for localhost:1883
[14:32:20] kinect-hub - INFO: Initializing Kinect v1...
[14:32:21] kinect-hub - INFO: MQTT connected successfully
[14:32:21] kinect-hub - INFO: Starting Kinect polling...
[14:32:21] kinect-hub - INFO: Publishing to workshop.sensors.kinect.* topics
```

**Terminal 3 - Action Mapper:**
```bash
cd D:/indigoNx/workshop-bus
python action_mapper.py
```

Expected output:
```
[14:32:25] action-mapper - INFO: Loaded 2 action rules
[14:32:25] action-mapper - INFO:   Rule 1: workshop.sensors.kinect.gesture | gesture=hand_raised | 2 actions
[14:32:25] action-mapper - INFO:   Rule 2: workshop.sensors.kinect.gesture | gesture=hand_lowered | 2 actions
[14:32:25] action-mapper - INFO: MQTT configured for localhost:1883
[14:32:25] action-mapper - INFO: Starting Action Mapper...
[14:32:25] action-mapper - INFO: MQTT connected
[14:32:25] action-mapper - INFO: Subscribed to workshop/sensors/kinect/gesture
[14:32:25] action-mapper - INFO: Action Mapper started successfully
```

## Testing

### 1. Health Check

```bash
curl http://localhost:8000/health
```

Response: `{"status": "ok"}`

### 2. List Registered Messages

```bash
curl http://localhost:8000/schema
```

### 3. Query Bus State

```bash
# Get all current state
curl http://localhost:8000/state

# Get specific message state
curl http://localhost:8000/state/workshop.sensors.kinect.gesture
```

### 4. Simulate Gesture Event (Manual MQTT)

```bash
# Install mosquitto-clients if needed
# Then publish a test gesture
mosquitto_pub -h localhost -p 1883 -t "workshop/sensors/kinect/gesture" \
  -m '{"gesture": "hand_raised", "confidence": 0.95, "timestamp": 1234567890}'
```

Expected behavior:
- Action Mapper receives the gesture
- Matches against rules in `action_config.yaml`
- Executes configured actions (HTTP POST to ViewShift, MQTT publish to WLED, etc.)

### 5. Live Gesture Detection (with Kinect)

1. Start Kinect Hub (as above)
2. Point Kinect at user
3. Raise hand above head
4. Watch logs:
   ```
   [14:32:35] kinect-hub - INFO: Gesture detected: hand_raised
   [14:32:35] action-mapper - INFO: Gesture event: hand_raised (confidence: 0.95)
   [14:32:35] action-mapper - INFO: Matched rule with 2 action(s)
   [14:32:35] action-mapper - INFO:   Action http → http://localhost:8000/scene/activate: ✓
   [14:32:35] action-mapper - INFO:   Action mqtt → workshop/lights/wled/command: ✓
   ```
5. ViewShift scene should switch to "focus" within 500ms

### 6. Integration with Vessel

If Vessel is running and subscribed to workshop sensor data:
- Kinect gestures will be injected into Ollama context
- Example context: "Kinect tracking 1 user(s). Gesture detected: hand_raised (confidence: 95%)"
- Voice intent can now reference gestures: "What gesture just happened?" → Vessel reads context

## Configuration

### `config.yaml` (Bus)

```yaml
mqtt:
  broker: "localhost"
  port: 1883

bus:
  state_retention_ms: 5000
  max_queue_size: 1000
  thread_pool_size: 4

http:
  host: "localhost"
  port: 8000
```

### `kinect-hub/config.yaml`

```yaml
kinect:
  poll_rate_hz: 30
  publish_skeleton: true
  gestures:
    detect_hand_raised: true
    hand_raised_threshold: 0.15  # meters above shoulder
    confidence_min: 0.8
```

### `action_config.yaml`

Define gesture → action mappings. Edit to change behavior without restarting services.

## Future Extensions

### Phase 2: CAN Gateway (Physical Wired Nodes)

- ESP32 button nodes send CAN frames
- CAN gateway decodes → publishes to bus as `workshop.input.button.pressed`
- Action rules pick it up automatically—no code changes

### Phase 3: Custom Sensors

- Temperature sensor → `workshop.sensors.temperature.reading`
- Motion detector → `workshop.sensors.motion.detected`
- Just add to schema, wire up sensor driver, done

### Phase 4: Multi-Modal Orchestration

- Combine multiple sensors in complex rules
- Example: "If (hand_raised AND motion_detected AND time > 18:00) → dim lights + lower display"
- All in YAML, no Python changes

## Troubleshooting

### MQTT Connection Failed

**Error:** `Failed to connect to MQTT broker`

- Ensure Mosquitto is running: `mosquitto -p 1883`
- Or ensure Vessel hub is running (it provides the broker)
- Check firewall: `netstat -an | grep 1883` should show LISTENING

### Kinect Not Detected

**Error:** `Failed to open Kinect device`

- Ensure Kinect v1 is plugged in via USB
- Install libfreenect: `pip install freenect`
- Check device: `lsusb | grep -i kinect`

### Gestures Not Detected

**Error:** Kinect polling but no gesture events

- Check Kinect has line of sight to user
- Increase `publish_skeleton: true` in kinect-hub config to verify frames are flowing
- Lower `confidence_min` threshold in gesture config
- Check logs for skeleton data

### ViewShift Scene Doesn't Activate

**Error:** Action mapper publishes, but ViewShift doesn't respond

- Ensure ViewShift is running: `python viewshift/run.py`
- Verify HTTP listener started: check logs for `HTTP listener started on localhost:8000`
- Test manually: `curl -X POST http://localhost:8000/scene/activate -d '{"scene": "focus"}'`
- Scene name must match exactly (case-insensitive)

## Performance Notes

- **Kinect polling:** 30 FPS (33ms/frame), no frame drops under normal load
- **Message delivery:** <100ms from publish to subscriber callback
- **Gesture detection latency:** <100ms from joint data to gesture event
- **Scene activation latency:** <500ms from gesture to display switch
- **State queries:** <50ms for HTTP state endpoint

## Philosophy

1. **Decoupling:** Sensors emit data, services independently decide what to do
2. **Configuration-driven:** Change behavior by editing YAML, not code
3. **Transport-agnostic:** MQTT today, CAN gateway tomorrow—interface unchanged
4. **Extensible:** Add new sensors, gestures, actions by updating schema + config
5. **Local-first:** No cloud, no subscriptions, everything runs offline on local hardware

## See Also

- `workshop_schema.yaml` — Message type definitions
- `action_config.yaml` — Gesture → action mappings
- `kinect-hub/config.yaml` — Kinect gesture thresholds
- `D:/indigoNx/viewshift/` — ViewShift HTTP listener integration
- `D:/indigoNx/vessel/` — Vessel Workshop Bus integration
