import asyncio
import json
import sys
from contextlib import suppress
from types import ModuleType
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from httpx2 import ASGITransport, AsyncClient

from app.engine import Outcome, process_event
from app.main import create_app
from app.responses import ACK, COMPILATION_FAILED, EventResponse

CUSTOMER = {
    "id": "C-1", "segment": "GENERAL", "age_band": "26-35", "account_age_days": 10,
    "last_active_days": 0, "avg_monthly_out": 0, "home_geo": "Dhaka",
}


def event(seq, kind="SIM_SWAP", session="S-1", **fields):
    return {
        "session_id": session,
        "seq": seq,
        "ts": f"2026-12-10T23:00:{seq:02d}+06:00",
        "received_at": f"2026-12-10T23:00:{seq + 1:02d}+06:00",
        "type": kind,
        **({"customer": CUSTOMER} if kind == "SIM_SWAP" else {}),
        **fields,
    }


def rules(version):
    return {"version": version, "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}


def start(session="S-1", gap_ms=200, version="initial"):
    return event(1, "SESSION_START", session, config={
        "night_start": "2026-12-10T23:00:00+06:00",
        "night_end": "2026-12-11T05:00:00+06:00",
        "hold_capacity_per_hour": 1,
        "gap_timeout_ms": gap_ms,
        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100}],
        "rules": rules(version),
    })


class SequencingTests(IsolatedAsyncioTestCase):
    async def setup_service(self, processor):
        app = create_app(processor)
        self.sessions = app.state.sessions
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.sessions.close)
        self.addAsyncCleanup(self.client.aclose)

    async def post(self, payload):
        return await self.client.post("/decide", json=payload)

    async def wait_pending(self, seq, session="S-1"):
        async with asyncio.timeout(1):
            while seq not in self.sessions._sessions[session].pending:
                await asyncio.sleep(0.001)

    def assert_event_response(self, response, status, body):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.content, body)

    async def test_out_of_order_update_and_pending_duplicate_then_end(self):
        began_update = asyncio.Event()
        release_update = asyncio.Event()
        seen = []

        async def process(request, _, _session):
            state = self.sessions._sessions[request["session_id"]]
            seen.append((request["seq"], state.ruleset))
            if request["type"] == "SESSION_START":
                return Outcome(ACK, "initial")
            if request["type"] == "RULES_UPDATE":
                began_update.set()
                await release_update.wait()
                return Outcome(ACK, request["rules"]["version"])
            return Outcome(ACK)

        await self.setup_service(process)
        self.assert_event_response(await self.post(start()), 200, ACK.body)
        await self.post(event(2))
        update = event(4, "RULES_UPDATE", rules=rules("updated"))
        update_task = asyncio.create_task(self.post(update))
        await self.wait_pending(4)
        end_task = asyncio.create_task(self.post(event(5, "SESSION_END")))
        await self.wait_pending(5)
        self.assertFalse(began_update.is_set())
        self.assert_event_response(await self.post(event(3)), 200, ACK.body)
        await asyncio.wait_for(began_update.wait(), 1)
        retry = dict(reversed(list(update.items())))
        retry["received_at"] = "2026-12-10T23:00:06+06:00"
        duplicate = asyncio.create_task(self.post(retry))
        conflict = await self.post({**update, "rules": rules("changed")})
        self.assert_event_response(conflict, 409, b'{"error":"PAYLOAD_MISMATCH"}')
        await asyncio.sleep(0)
        self.assertFalse(duplicate.done())
        self.assertFalse(end_task.done())
        release_update.set()
        for response in await asyncio.gather(update_task, duplicate, end_task):
            self.assert_event_response(response, 200, ACK.body)

        self.assertEqual(seen, [(1, None), (2, "initial"), (3, "initial"), (4, "initial"), (5, "updated")])
        state = self.sessions._sessions["S-1"]
        self.assertTrue(state.ended)
        self.assertEqual([item["seq"] for item in state.history], [1, 2, 3, 4, 5])
        self.assert_event_response(await self.post(start()), 200, ACK.body)
        self.assert_event_response(await self.post(event(3)), 200, ACK.body)
        self.assert_event_response(await self.post(update), 200, ACK.body)
        self.assertEqual(state.ruleset, "updated")
        self.assertEqual(len(seen), 5)

    async def test_concurrent_duplicate_start_is_shielded_from_client_cancellation(self):
        release = asyncio.Event()
        calls = []

        async def process(request, _, _session):
            calls.append(request["seq"])
            await release.wait()
            return Outcome(ACK, "compiled")

        await self.setup_service(process)
        original = asyncio.create_task(self.post(start()))
        async with asyncio.timeout(1):
            while not calls:
                await asyncio.sleep(0.001)
        duplicate = asyncio.create_task(self.post(start()))
        await asyncio.sleep(0)
        original.cancel()
        with suppress(asyncio.CancelledError):
            await original
        release.set()
        self.assert_event_response(await duplicate, 200, ACK.body)
        self.assert_event_response(await self.post(start()), 200, ACK.body)
        self.assertEqual(calls, [1])
        self.assertEqual(self.sessions._sessions["S-1"].next_seq, 2)

    async def test_consecutive_gaps_ignore_late_copies_and_allow_another_session(self):
        calls = []

        async def process(request, _, _session):
            calls.append((request["session_id"], request["seq"]))
            return Outcome(ACK)

        await self.setup_service(process)
        await self.post(start(gap_ms=80))
        fourth = asyncio.create_task(self.post(event(4)))
        await self.wait_pending(4)
        first_gap = self.sessions._sessions["S-1"].gap_deadline
        self.assertIsNotNone(first_gap)
        sixth = asyncio.create_task(self.post(event(6, "SESSION_END")))
        await self.wait_pending(6)
        self.assertEqual(self.sessions._sessions["S-1"].gap_deadline, first_gap)
        self.assert_event_response(await self.post(start("S-2")), 200, ACK.body)
        self.assert_event_response(await self.post(event(2, session="S-2")), 200, ACK.body)
        self.assertFalse(sixth.done())
        self.assert_event_response(await fourth, 200, ACK.body)
        second_gap = self.sessions._sessions["S-1"].gap_deadline
        self.assertIsNotNone(second_gap)
        self.assertGreater(second_gap, first_gap)
        self.assertFalse(sixth.done())
        self.assert_event_response(await self.post(event(2)), 409, b'{"error":"STALE_SEQ"}')
        self.assert_event_response(await sixth, 200, ACK.body)
        self.assert_event_response(await self.post(event(5)), 409, b'{"error":"STALE_SEQ"}')
        self.assertEqual(calls, [("S-1", 1), ("S-2", 1), ("S-2", 2), ("S-1", 4), ("S-1", 6)])

    async def test_invalid_event_does_not_consume_the_missing_slot(self):
        calls = []

        async def process(request, _, _session):
            calls.append(request["seq"])
            return Outcome(ACK)

        await self.setup_service(process)
        await self.post(start(gap_ms=1000))
        later = asyncio.create_task(self.post(event(3)))
        await self.wait_pending(3)
        invalid = event(2, "LOGIN", customer=CUSTOMER, geo="Dhaka", device_id="D-1", success=0)
        self.assert_event_response(await self.post(invalid), 400, b'{"error":"INVALID_FIELD"}')
        self.assertEqual(self.sessions._sessions["S-1"].next_seq, 2)
        self.assertFalse(later.done())
        self.assert_event_response(await self.post({**invalid, "success": False}), 200, ACK.body)
        self.assert_event_response(await later, 200, ACK.body)
        self.assertEqual(calls, [1, 2, 3])
        self.assertIsNone(self.sessions._sessions["S-1"].gap_deadline)

    async def test_payload_comparison_is_type_strict_and_keeps_raw_fields(self):
        processed_seqs = []

        async def process(request, _, _session):
            self.assertNotIn("extra", request)
            processed_seqs.append(request["seq"])
            return Outcome(ACK)

        await self.setup_service(process)
        await self.post(start())
        extra = {"nested": [True, 1, "one"], "received_at": "part of the payload"}
        original = event(2, extra=extra)
        self.assert_event_response(await self.post(original), 200, ACK.body)
        retry = {**original, "received_at": "2026-12-10T23:00:04+06:00"}
        self.assert_event_response(await self.post(retry), 200, ACK.body)
        self.assertEqual(processed_seqs, [1, 2])
        for candidate in [
            {**retry, "extra": {**extra, "nested": [1, 1, "one"]}},
            {**original, "extra": {**extra, "nested": [True, 1.0, "one"]}},
            {**original, "extra": {**extra, "nested": [1, True, "one"]}},
            {**original, "extra": {**extra, "received_at": "changed payload field"}},
        ]:
            self.assert_event_response(await self.post(candidate), 409, b'{"error":"PAYLOAD_MISMATCH"}')

        payload = json.dumps(event(3))[:-1]
        self.assert_event_response(
            await self.client.post("/decide", content=payload + ',"extra":1e401}'), 200, ACK.body
        )
        self.assert_event_response(
            await self.client.post("/decide", content=payload + ',"extra":2e401}'),
            409, b'{"error":"PAYLOAD_MISMATCH"}',
        )

    async def test_adapter_replays_422_and_keeps_the_previous_ruleset(self):
        compiled = []
        compiler = ModuleType("app.rules.compiler")

        class CompilationError(Exception):
            pass

        async def compile_ruleset(raw):
            version = raw["version"]
            compiled.append(version)
            if version.startswith("bad"):
                raise CompilationError()
            return version

        compiler.CompilationError = CompilationError
        compiler.compile_ruleset = compile_ruleset
        compiler.default_only = lambda raw: ("default", raw["default"]["decision"])
        modules = {"app.rules": ModuleType("app.rules"), "app.rules.compiler": compiler}

        await self.setup_service(process_event)
        with patch.dict(sys.modules, modules):
            bad_start = start(version="bad-start")
            self.assert_event_response(await self.post(bad_start), 422, COMPILATION_FAILED.body)
            state = self.sessions._sessions["S-1"]
            self.assertIsNone(state.ruleset)
            self.assertEqual(state.config["rules"]["default"]["decision"], "APPROVE")
            self.assertEqual(state.accounts, {"A-1": "C-1"})
            update = event(2, "RULES_UPDATE", rules=rules("good"))
            self.assert_event_response(await self.post(update), 200, ACK.body)
            bad_update = event(3, "RULES_UPDATE", rules=rules("bad-update"))
            self.assert_event_response(await self.post(bad_update), 422, COMPILATION_FAILED.body)
            self.assertEqual(state.ruleset, "good")
            self.assert_event_response(await self.post(event(4, "SESSION_END")), 200, ACK.body)
            for payload in (bad_start, bad_update):
                self.assert_event_response(await self.post(payload), 422, COMPILATION_FAILED.body)
        self.assertEqual(compiled, ["bad-start", "good", "bad-update"])

    async def test_unavailable_compiler_retains_the_night_without_success(self):
        await self.setup_service(process_event)
        with patch.dict(sys.modules, {"app.rules": None, "app.rules.compiler": None}):
            initial = start()
            self.assert_event_response(await self.post(initial), 422, COMPILATION_FAILED.body)
            self.assert_event_response(await self.post(initial), 422, COMPILATION_FAILED.body)
            self.assert_event_response(await self.post(event(2)), 200, ACK.body)
        state = self.sessions._sessions["S-1"]
        self.assertEqual(state.config["rules"]["default"]["decision"], "APPROVE")
        self.assertIsNone(state.ruleset)
        self.assertEqual([item["seq"] for item in state.history], [1, 2])

    async def test_budget_includes_gap_and_compilation_without_global_waiting(self):
        compiler = ModuleType("app.rules.compiler")
        compilation_started = asyncio.Event()
        release = asyncio.Event()

        async def compile_ruleset(raw):
            if raw["version"] == "delayed":
                compilation_started.set()
                await release.wait()
            return raw["version"]

        compiler.CompilationError = type("CompilationError", (Exception,), {})
        compiler.compile_ruleset = compile_ruleset
        compiler.default_only = lambda raw: raw["default"]
        modules = {"app.rules": ModuleType("app.rules"), "app.rules.compiler": compiler}

        await self.setup_service(process_event)
        loop = asyncio.get_running_loop()
        with patch.dict(sys.modules, modules):
            await self.post(start(gap_ms=1500))
            began = loop.time()
            delayed = asyncio.create_task(self.post(event(3, "RULES_UPDATE", rules=rules("delayed"))))
            await asyncio.wait_for(compilation_started.wait(), 3)
            self.assertFalse(delayed.done())
            self.assert_event_response(await self.post(start("S-2")), 200, ACK.body)
            health = await self.client.get("/health")
            self.assert_event_response(health, 200, b'{"status":"ok"}')
            await asyncio.sleep(0.1)
            release.set()
            self.assert_event_response(await delayed, 200, ACK.body)
            elapsed = loop.time() - began
            self.assertGreaterEqual(elapsed, 1.55)
            self.assertLess(elapsed, 8)

    async def test_processing_and_queue_timeouts_do_not_commit_and_allow_retries(self):
        release = asyncio.Event()
        seen = []

        async def process(request, _, _session):
            seen.append(request["seq"])
            if request["seq"] == 2:
                await release.wait()
            return Outcome(EventResponse.json(200, {"seq": request["seq"]}))

        await self.setup_service(process)
        await self.post(start(gap_ms=1000))
        loop = asyncio.get_running_loop()
        queued = await self.sessions.submit(event(3), loop.time() + 0.04)
        self.assertEqual(queued.status_code, 504)
        running = await self.sessions.submit(event(2), loop.time() + 0.04)
        self.assertEqual(running.status_code, 504)
        state = self.sessions._sessions["S-1"]
        self.assertEqual(list(state.completed), [1])
        self.assertEqual(state.next_seq, 2)
        release.set()
        self.assert_event_response(await self.post(event(2)), 200, b'{"seq":2}')
        self.assert_event_response(await self.post(event(3)), 200, b'{"seq":3}')
        self.assertEqual(seen, [1, 2, 2, 3])

    async def test_compiler_timeout_consumes_the_sequence_as_422(self):
        compiler = ModuleType("app.rules.compiler")
        calls = []

        async def compile_ruleset(raw):
            calls.append(raw["version"])
            if raw["version"] == "slow":
                await asyncio.sleep(10)
            return raw["version"]

        compiler.CompilationError = type("CompilationError", (Exception,), {})
        compiler.compile_ruleset = compile_ruleset
        compiler.default_only = lambda raw: raw["default"]
        modules = {"app.rules": ModuleType("app.rules"), "app.rules.compiler": compiler}

        await self.setup_service(process_event)
        with patch.dict(sys.modules, modules):
            await self.post(start())
            update = event(2, "RULES_UPDATE", rules=rules("slow"))
            response = await self.sessions.submit(update, asyncio.get_running_loop().time() + 0.15)
            self.assertEqual(response, COMPILATION_FAILED)
            self.assert_event_response(await self.post(update), 422, COMPILATION_FAILED.body)
            self.assert_event_response(await self.post(event(3, "SESSION_END")), 200, ACK.body)
        self.assertEqual(calls, ["initial", "slow"])
        self.assertEqual(self.sessions._sessions["S-1"].ruleset, "initial")

    async def test_retry_can_replace_configuration_after_unaccepted_start(self):
        async def process(request, _, _session):
            version = request["config"]["rules"]["version"]
            if version == "slow":
                await asyncio.sleep(10)
            return Outcome(ACK, version)

        await self.setup_service(process)
        loop = asyncio.get_running_loop()
        expired = await self.sessions.submit(start(version="slow"), loop.time() + 0.04)
        self.assertEqual(expired.status_code, 504)
        self.assert_event_response(await self.post(event(2)), 400, b'{"error":"UNKNOWN_SESSION"}')

        replacement = start(version="ready", gap_ms=25)
        replacement["config"]["accounts"][0]["customer_id"] = "C-2"
        self.assert_event_response(await self.post(replacement), 200, ACK.body)
        state = self.sessions._sessions["S-1"]
        self.assertEqual(state.accounts, {"A-1": "C-2"})
        self.assertEqual(state.config["gap_timeout_ms"], 25)
        self.assertEqual(state.ruleset, "ready")
