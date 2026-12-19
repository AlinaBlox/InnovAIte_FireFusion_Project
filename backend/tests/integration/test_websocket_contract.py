"""Verify the REST and WebSocket contract with a controlled broker prediction.

Run only with explicitly configured test endpoints on an isolated stack.
The synthetic prediction verifies delivery, not AI model inference.
"""
import asyncio
import json
import os

import aio_pika
import pytest
import websockets

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_websocket_payload_uses_same_final_contract_as_rest(
    http, firefusion_url, valid_forecast, preserve_forecast_cache
):
    ws_url = os.getenv("FORECAST_WEBSOCKET_URL")
    broker_url = os.getenv("FORECAST_TEST_BROKER_URL")
    if not ws_url or not broker_url:
        pytest.skip("Configure both WebSocket and broker URLs for the isolated test stack")

    # Subscribe before publishing so the listener can receive the actual event.
    async with websockets.connect(ws_url, open_timeout=5) as websocket:
        connection = await aio_pika.connect_robust(broker_url, timeout=5)
        async with connection:
            channel = await connection.channel()
            await channel.declare_queue("predictions", durable=True)
            await channel.default_exchange.publish(
                aio_pika.Message(body=json.dumps(valid_forecast).encode()),
                routing_key="predictions",
                timeout=5,
            )
            raw = await asyncio.wait_for(websocket.recv(), timeout=20)
        ws_payload = json.loads(raw)

    rest = http.get(f"{firefusion_url}/api/bushfire-forecast")
    assert rest.status_code == 200
    rest_payload = rest.json()
    assert ws_payload["type"] == rest_payload["type"] == "FeatureCollection"
    assert ws_payload["features"] == rest_payload["features"] == valid_forecast["features"]
    assert ws_payload["meta"]["status"] == rest_payload["meta"]["status"] == "live"
    assert ws_payload["meta"]["generated_at"] == rest_payload["meta"]["generated_at"]
    assert ws_payload["meta"]["stale_after_seconds"] == rest_payload["meta"]["stale_after_seconds"]
