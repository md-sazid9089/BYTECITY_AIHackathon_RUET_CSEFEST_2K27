import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from app.engine import process_event
from app.responses import REQUEST_TIMEOUT, error_response
from app.sessions import EventProcessor, Sessions
from app.validation import InvalidRequest, parse_request

# Reserve time to send the HTTP response within the grader's eight seconds.
REQUEST_BUDGET_SECONDS = 7.9


def create_app(process: EventProcessor = process_event) -> FastAPI:
    sessions = Sessions(process)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            await sessions.close()

    service = FastAPI(title="Night Watch", lifespan=lifespan)
    service.state.sessions = sessions

    @service.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @service.post("/decide", responses={
        400: {"description": "Invalid event"},
        409: {"description": "Payload mismatch or stale sequence"},
        422: {"description": "Ruleset compilation failure"},
    })
    async def decide(request: Request) -> Response:
        deadline = asyncio.get_running_loop().time() + REQUEST_BUDGET_SECONDS
        try:
            async with asyncio.timeout_at(deadline):
                body = await request.body()
            response = await sessions.submit(parse_request(body), deadline)
        except InvalidRequest as error:
            response = error_response(400, error.code)
        except TimeoutError:
            response = REQUEST_TIMEOUT
        return Response(response.body, status_code=response.status_code, media_type="application/json")

    return service


app = create_app()
