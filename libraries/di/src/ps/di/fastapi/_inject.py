from typing import Any

from fastapi import Depends
from fastapi.requests import HTTPConnection

from ._middleware import SCOPE_KEY


def inject(key: Any) -> Any:
    def resolve(connection: HTTPConnection) -> Any:
        container = connection.scope.get(SCOPE_KEY)
        if container is None:
            raise RuntimeError("DIScopeMiddleware is not installed: call app.add_middleware(DIScopeMiddleware, di=di)")
        return container.require(key)

    return Depends(resolve)
