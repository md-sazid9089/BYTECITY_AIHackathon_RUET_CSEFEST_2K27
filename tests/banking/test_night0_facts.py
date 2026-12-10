import asyncio
import json
from pathlib import Path
from uuid import uuid4

from httpx2 import ASGITransport, AsyncClient

from app.contracts import FactContext
from app.features import resolve_fact
from app.main import create_app


def test_real_resolver_reads_night0_history_in_processed_order():
    fixture_path = Path(__file__).resolve().parents[2] / "Night_Watch_Night_0.json"
    fixture = json.loads(fixture_path.read_bytes())
    deliveries = {item["event"]["seq"]: item for item in fixture["deliveries"]}
    session_id = uuid4().hex

    async def run():
        app = create_app()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            async def send(seq):
                return await client.post(
                    "/decide", json={**deliveries[seq]["event"], "session_id": session_id}
                )

            assert (await send(1)).status_code in {200, 422}
            assert (await send(2)).status_code == 200
            early, late = fixture["waves"][0]["order"]
            pending = asyncio.create_task(send(early))
            session = app.state.sessions._sessions[session_id]
            async with asyncio.timeout(1):
                while early not in session.pending:
                    await asyncio.sleep(0.001)
            assert (await send(late)).status_code == 200
            assert (await pending).status_code == 200
            assert (await send(5)).status_code in {200, 422}

        assert [event["seq"] for event in session.history] == [1, 2, 3, 4, 5]
        event = {**deliveries[6]["event"], "session_id": session_id}
        context = FactContext(
            event, tuple(session.history), session.ledger.balances[event["account_id"]],
            frozenset(session.confirmed_fraud_payees),
        )
        expected = deliveries[6]["body"]["facts"]
        for keyword, value in expected.items():
            actual = resolve_fact(keyword, context)
            assert type(actual) is type(value) and actual == value, keyword

    asyncio.run(run())
