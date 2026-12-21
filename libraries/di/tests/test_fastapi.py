from typing import Annotated, Callable, Iterator, List

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from ps.di import DI, Lifetime
from ps.di.fastapi import DIScopeMiddleware, inject

from .conftest import Counter, DependentService, Service


@pytest.fixture
def events() -> List[str]:
    return []


@pytest.fixture
def app(di: DI, events: List[str]) -> FastAPI:
    def open_service() -> Iterator[Service]:
        events.append("open")
        yield Service("s")
        events.append("close")

    di.register(Counter).implementation(Counter)
    di.register(Service, Lifetime.SCOPED).factory(open_service)
    di.register(DependentService, Lifetime.TRANSIENT).implementation(DependentService)
    app = FastAPI()
    app.add_middleware(DIScopeMiddleware, di=di)
    return app


def test_one_instance_per_request_and_shared_singleton(app: FastAPI, di: DI, events: List[str]):
    seen: List[Service] = []

    @app.get("/")
    def route(
        service: Annotated[Service, inject(Service)],
        dependent: Annotated[DependentService, inject(DependentService)],
        counter: Annotated[Counter, inject(Counter)],
    ) -> bool:
        seen.append(service)
        counter.increment()
        return dependent.service is service

    client = TestClient(app)
    assert client.get("/").json() is True
    assert client.get("/").json() is True

    assert seen[0] is not seen[1]
    assert di.require(Counter).value == 2
    assert events == ["open", "close", "open", "close"]


def test_part_is_created_only_when_the_route_needs_it(app: FastAPI, events: List[str]):
    @app.get("/plain")
    def plain() -> str:
        return "ok"

    @app.get("/lazy")
    def lazy(use: bool, service: Annotated[Callable[[], Service], inject(Callable[[], Service])]) -> str:
        return service().name if use else "unused"

    client = TestClient(app)
    client.get("/plain")
    assert client.get("/lazy", params={"use": False}).json() == "unused"
    assert events == []

    assert client.get("/lazy", params={"use": True}).json() == "s"
    assert events == ["open", "close"]


def test_scope_stays_open_while_a_response_streams(app: FastAPI, events: List[str]):
    @app.get("/")
    def route(service: Annotated[Service, inject(Service)]) -> StreamingResponse:
        def body() -> Iterator[str]:
            events.append("stream")
            yield service.name

        return StreamingResponse(body())

    assert TestClient(app).get("/").text == "s"
    assert events == ["open", "stream", "close"]


def test_websocket_has_one_scope(app: FastAPI, events: List[str]):
    @app.websocket("/")
    async def route(socket: WebSocket, service: Annotated[Service, inject(Service)]) -> None:
        await socket.accept()
        await socket.send_text(service.name)
        await socket.close()

    with TestClient(app).websocket_connect("/") as socket:
        assert socket.receive_text() == "s"

    assert events == ["open", "close"]


def test_missing_registration_and_middleware_are_explained():
    def route(service: Annotated[Service, inject(Service)]) -> str:
        return service.name

    without_registration, without_middleware = FastAPI(), FastAPI()
    without_registration.add_middleware(DIScopeMiddleware, di=DI())
    for app in (without_registration, without_middleware):
        app.get("/")(route)

    with pytest.raises(ValueError, match="Cannot resolve required dependency"):
        TestClient(without_registration).get("/")
    with pytest.raises(RuntimeError, match="add_middleware"):
        TestClient(without_middleware).get("/")
