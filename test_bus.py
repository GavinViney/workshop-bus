"""
Workshop Bus Test Utility
Quick validation of bus setup and message flow
"""

import json
import time
import requests
import paho.mqtt.client as mqtt
from typing import Optional

BROKER = "localhost"
BUS_PORT = 8000
MQTT_PORT = 1883


def test_mqtt_connection() -> bool:
    """Test MQTT broker connectivity"""
    print("\n[TEST] MQTT Broker Connection...")
    try:
        client = mqtt.Client()
        client.connect(BROKER, MQTT_PORT, 60)
        client.loop_start()
        time.sleep(0.5)
        client.loop_stop()
        print("  ✓ MQTT broker reachable at {}:{}".format(BROKER, MQTT_PORT))
        return True
    except Exception as e:
        print(f"  ✗ Failed to connect to MQTT: {e}")
        return False


def test_bus_health() -> bool:
    """Test Workshop Bus health endpoint"""
    print("\n[TEST] Bus Health Check...")
    try:
        response = requests.get(f"http://{BROKER}:{BUS_PORT}/health", timeout=2)
        if response.status_code == 200:
            print(f"  ✓ Bus responding at http://{BROKER}:{BUS_PORT}")
            return True
        else:
            print(f"  ✗ Bus returned {response.status_code}")
            return False
    except requests.ConnectionError:
        print(f"  ✗ Cannot reach bus at http://{BROKER}:{BUS_PORT}")
        print(f"    Ensure workshop-bus is running: python bus.py")
        return False
    except Exception as e:
        print(f"  ✗ Error: {e}")
        return False


def test_schema_load() -> bool:
    """Test schema registry"""
    print("\n[TEST] Schema Registry...")
    try:
        response = requests.get(f"http://{BROKER}:{BUS_PORT}/schema", timeout=2)
        if response.status_code == 200:
            data = response.json()
            messages = data.get('messages', [])
            print(f"  ✓ Schema loaded with {len(messages)} message types")
            if 'workshop.sensors.kinect.gesture' in messages:
                print(f"    - workshop.sensors.kinect.gesture: ✓")
            if 'workshop.display.scene_active' in messages:
                print(f"    - workshop.display.scene_active: ✓")
            return True
        else:
            print(f"  ✗ Schema endpoint returned {response.status_code}")
            return False
    except Exception as e:
        print(f"  ✗ Error loading schema: {e}")
        return False


def test_state_query() -> bool:
    """Test state store query"""
    print("\n[TEST] State Store Query...")
    try:
        response = requests.get(f"http://{BROKER}:{BUS_PORT}/state", timeout=2)
        if response.status_code == 200:
            data = response.json()
            state_count = len(data)
            print(f"  ✓ State query successful ({state_count} messages in store)")
            if state_count > 0:
                first_msg = list(data.keys())[0]
                print(f"    - Latest: {first_msg}")
            return True
        else:
            print(f"  ✗ State endpoint returned {response.status_code}")
            return False
    except Exception as e:
        print(f"  ✗ Error querying state: {e}")
        return False


def test_publish_message() -> bool:
    """Test publishing a test message to bus"""
    print("\n[TEST] Message Publishing...")
    try:
        client = mqtt.Client()
        client.connect(BROKER, MQTT_PORT, 60)
        client.loop_start()

        # Publish test gesture
        test_payload = {
            "gesture": "hand_raised",
            "confidence": 0.95,
            "user_id": 0,
            "timestamp": int(time.time() * 1000)
        }

        result = client.publish(
            "workshop/sensors/kinect/gesture",
            json.dumps(test_payload)
        )

        time.sleep(0.5)
        client.loop_stop()

        if result.rc == mqtt.MQTT_ERR_SUCCESS:
            print(f"  ✓ Test message published to workshop/sensors/kinect/gesture")

            # Query state to verify it was received
            time.sleep(0.1)
            response = requests.get(
                f"http://{BROKER}:{BUS_PORT}/state/workshop.sensors.kinect.gesture",
                timeout=2
            )
            if response.status_code == 200:
                data = response.json()
                if data.get('payload', {}).get('gesture') == 'hand_raised':
                    print(f"  ✓ Message stored in state: gesture={data['payload']['gesture']}")
                    return True
            else:
                print(f"  ✗ Message published but state query failed")
                return False
        else:
            print(f"  ✗ Publish failed: {result.rc}")
            return False

    except Exception as e:
        print(f"  ✗ Error: {e}")
        return False


def test_viewshift_endpoint() -> bool:
    """Test ViewShift HTTP endpoint"""
    print("\n[TEST] ViewShift HTTP Endpoint...")
    try:
        response = requests.get("http://localhost:8000/health", timeout=2)
        if response.status_code == 200:
            print(f"  ✓ ViewShift HTTP listener responding")
            return True
    except requests.ConnectionError:
        print(f"  ✗ Cannot reach ViewShift at http://localhost:8000")
        print(f"    Ensure ViewShift is running: python viewshift/run.py")
        return False
    except Exception as e:
        print(f"  ✗ Error: {e}")
        return False


def main():
    """Run all tests"""
    print("=" * 60)
    print("  Workshop Bus Test Suite")
    print("=" * 60)

    results = []

    results.append(("MQTT Broker", test_mqtt_connection()))
    results.append(("Bus Health", test_bus_health()))
    results.append(("Schema Registry", test_schema_load()))
    results.append(("State Store", test_state_query()))
    results.append(("Message Publishing", test_publish_message()))
    results.append(("ViewShift Endpoint", test_viewshift_endpoint()))

    # Summary
    print("\n" + "=" * 60)
    print("  Test Summary")
    print("=" * 60)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for name, result in results:
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"  {status:8} {name}")

    print(f"\n  {passed}/{total} tests passed")

    if passed == total:
        print("\n  ✓ All systems operational!")
    else:
        print(f"\n  ✗ {total - passed} test(s) failed")
        print("  See above for details")

    print("=" * 60)

    return passed == total


if __name__ == "__main__":
    import sys
    sys.exit(0 if main() else 1)
