from typing import Any, Awaitable, Callable, MutableMapping

from .._di import DI

SCOPE_KEY = "ps.di"


class DIScopeMiddleware:
    def __init__(self, app: Callable[..., Awaitable[None]], di: DI) -> None:
        self._app = app
        self._di = di

    async def __call__(self, scope: MutableMapping[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        async with self._di.scope_async() as container:
            scope[SCOPE_KEY] = container
            await self._app(scope, receive, send)
