# Overview

[![PyPI](https://img.shields.io/pypi/v/ps-dependency-injection)](https://pypi.org/project/ps-dependency-injection/)
[![Python](https://img.shields.io/pypi/pyversions/ps-dependency-injection)](https://pypi.org/project/ps-dependency-injection/)
[![License](https://img.shields.io/pypi/l/ps-dependency-injection)](https://pypi.org/project/ps-dependency-injection/)

PS DI is a lightweight, thread-safe dependency injection container for Python. It provides a `DI` class that manages service registration, resolution, and automatic constructor injection. Registrations support singleton and transient lifetimes, priority-based ordering, and resolution by type or string name.

For working project examples, see the [ps-poetry-examples](https://github.com/BlackGad/ps-poetry-examples) repository.

# Installation

```bash
pip install ps-dependency-injection
```

Or with Poetry:

```bash
poetry add ps-dependency-injection
```

# Quick Start

```python
from ps.di import DI, Lifetime

di = DI()

di.register(Logger).factory(Logger, "app")
di.register(UserRepository, Lifetime.TRANSIENT).implementation(UserRepository)

repo = di.resolve(UserRepository)
```

[View full example](https://github.com/BlackGad/ps-poetry/blob/main/examples/ps-dependency-injection/basic_usage_example.py)

# Register Services

The `register` method accepts a type (or string key), an optional `Lifetime`, and an optional `Priority`. It returns a `Binding` object that configures how the service is created.

* `.factory(callable, *args, **kwargs)` — Registers a callable that produces the service. Typed parameters not covered by explicit arguments are resolved from the container when the service is created, using the same injection rules as `satisfy`, so the order of registrations does not matter. Explicit positional and keyword arguments take precedence over container resolution. A callable that uses `yield` registers a [resource](#resources).
* `.implementation(cls)` — Registers a class whose constructor is invoked via `spawn`, allowing the container to inject known dependencies automatically.

```python
from ps.di import DI, Lifetime

di = DI()

# Singleton (default) — one shared instance
di.register(Logger).factory(Logger, "app")

# Transient — new instance on every resolve
di.register(UserRepository, Lifetime.TRANSIENT).implementation(UserRepository)
```

`Lifetime` values:

* `SINGLETON` — The factory is called once; all subsequent resolves return the same instance. This is the default.
* `TRANSIENT` — The factory is called on every resolve, producing a new instance each time. Its dependencies come from the container or scope that was asked.

A singleton belongs to the container it is registered in. Register it in a [scope](#scopes) to get one instance for that scope.

# Resolve Services

Use `resolve` to retrieve the highest-priority registration for a type, or `resolve_many` to retrieve all registrations ordered by priority.

```python
service = di.resolve(Logger)          # Logger | None
all_loggers = di.resolve_many(Logger) # list[Logger]
```

`resolve` returns `None` when no registration exists for the requested type. `resolve_many` returns an empty list in that case. Use `require` to get a `ValueError` instead of `None`.

When services need each other in a circle, resolving raises `CircularDependencyError` with the path, for example `Left -> Right -> Left`. A [lazy parameter](#lazy-parameters) breaks such a circle.

Both methods also accept a string type name instead of a class:

```python
service = di.resolve("Logger")
```

String resolution matches against the `__name__` attribute of registered types and raises `ValueError` when no match is found.

# Priority

Each registration carries a `Priority` that determines its position relative to other registrations for the same type. Higher-priority registrations are resolved first by `resolve` and appear earlier in the list returned by `resolve_many`.

```python
from ps.di import DI, Priority

di = DI()

di.register(NotificationService, priority=Priority.LOW).factory(NotificationService, "email")
di.register(NotificationService, priority=Priority.HIGH).factory(NotificationService, "sms")
di.register(NotificationService, priority=Priority.MEDIUM).factory(NotificationService, "push")

primary = di.resolve(NotificationService)  # sms (HIGH wins)
```

[View full example](https://github.com/BlackGad/ps-poetry/blob/main/examples/ps-dependency-injection/priority_example.py)

`Priority` values: `LOW` (default), `MEDIUM`, `HIGH`. When multiple registrations share the same priority, the most recently registered one wins.

# Spawn Objects

`spawn` instantiates a class without registering it, injecting constructor dependencies from the container automatically. It inspects type hints on `__init__` parameters and resolves them as follows:

* A parameter typed as `DI` or a subclass of `DI` receives the container itself.
* A parameter typed as `List[T]` receives the result of `resolve_many(T)`.
* A parameter typed as `Callable[[], T]` receives a [lazy factory](#lazy-parameters) for `T`.
* A parameter typed as `Optional[T]` or `T | None` receives the result of `resolve(T)`, falling back to the default value when nothing is registered.
* Any other typed parameter receives the result of `resolve(T)`. If `resolve` returns `None` and no default exists, `spawn` raises `ValueError`.
* A parameter **without a type annotation** is resolved by name: the parameter name is normalized (case-folded with underscores removed) and matched against the `__name__` of registered types using the same normalization. For example, a parameter named `application` matches a registered `Application` type, and `event_dispatcher` matches `EventDispatcher`.

Positional and keyword arguments passed to `spawn` override automatic resolution:

```python
from ps.di import DI

di = DI()
di.register(Logger).factory(Logger, "app")

repo = di.spawn(UserRepository)                       # Logger injected from container
repo = di.spawn(UserRepository, logger=custom_logger)  # explicit override
```

# Lazy Parameters

A parameter typed as `Callable[[], T]` receives a function that resolves `T` when it is called. Nothing is created before that, and the lifetime of `T` still applies.

```python
class ReportJob:
    def __init__(self, mailer: Callable[[], Mailer]) -> None:
        self._mailer = mailer

    def run(self, failed: bool) -> None:
        if failed:
            self._mailer().send("Report failed")  # Mailer is created here
```

`T` must be registered when the object is created; otherwise the parameter uses its default or raises `ValueError`. A registration for the exact callable type takes precedence.

# Satisfy Functions

`satisfy` binds a callable to dependencies resolved from the container at the time of the call, returning a new callable that accepts any remaining parameters at invocation time.

* Parameters with registered types are resolved from the container automatically.
* Parameters with defaults fall back to their default values when no registration exists.
* Parameters typed as `List[T]` receive all registered instances of `T`.
* Parameters typed as `Optional[T]` receive `None` when no registration exists.
* Parameters marked with `REQUIRED` are excluded from DI resolution and must be supplied by the caller.
* Parameters **without a type annotation** are resolved by name using the same normalization rules as `spawn` (case-folded, underscores removed, matched against registered type names).

```python
from ps.di import DI, REQUIRED

log_message = di.satisfy(format_log, message=REQUIRED)

print(log_message(message="Application started"))
print(log_message(message="Low disk space", level="WARNING"))
```

[View full example](https://github.com/BlackGad/ps-poetry/blob/main/examples/ps-dependency-injection/satisfy_example.py)

The returned callable accepts keyword arguments at invocation time. Any keyword argument passed at invocation time overrides the corresponding resolved value, including DI-resolved parameters.

# Scopes

`scope()` creates a child `DI` instance that inherits all registrations from the parent but maintains its own isolated registry. This is useful for per-request, per-session, or any other short-lived context that needs additional or overriding registrations without affecting the parent container.

Resolution in a scoped container follows these rules:

* `resolve` checks the scoped registry first; if nothing is registered, it falls through to the parent.
* `resolve_many` returns scoped registrations followed by parent registrations, with scoped results first.
* `spawn` and `satisfy` use the scoped resolver, so injected dependencies prefer scoped registrations.
* Name-based resolution (for untyped parameters) searches the scoped registry first, then the parent.
* A parameter typed as `DI` receives the scoped instance, not the parent.

Scopes support the context manager protocol. Exiting the `with` block clears the scoped registry and releases all singleton instances held by the scope, enabling deterministic cleanup of resources such as database connections or file handles.

```python
with di.scope() as request_scope:
    request_scope.register(RequestContext).factory(RequestContext, request_id)
    handler = request_scope.spawn(RequestHandler)
    handler.handle()
# scoped singletons released here; parent container unaffected
```

[View full example](https://github.com/BlackGad/ps-poetry/blob/main/examples/ps-dependency-injection/scope_example.py)

The root container supports the same context manager protocol. Exiting a `with di:` block clears all registrations and releases every singleton instance held by the container.

Scopes can be nested arbitrarily. Each level sees its own registrations plus all ancestor registrations, with closer scopes taking precedence.

Use `async with di.scope_async() as scope` in asynchronous code. It closes the scope in a worker thread, so a slow close does not block the event loop.

# Resources

A factory that uses `yield` registers a resource. The code after `yield` runs when the container or scope that created the instance exits. Resources close in reverse order of creation, and only those that were created.

```python
def open_session(settings: Settings) -> Iterator[Session]:
    session = Session(settings.url)
    try:
        yield session
    finally:
        session.close()

with di.scope() as scope:
    scope.register(Session).factory(open_session)
    scope.require(Session)  # opened here
# closed here
```

An error that ends the scope is raised at the `yield`, as in `contextlib.contextmanager`, so use `try`/`finally` for code that must always run. The error always leaves the scope. Asynchronous generators are not supported.

# Using with FastAPI

The library does not depend on FastAPI. To use both, keep two small pieces in your application: a middleware that opens a scope for each request, and a function that hands services from that scope to a route.

```python
from typing import Any, Callable

from fastapi import Depends
from fastapi.requests import HTTPConnection
from ps.di import DI


class DIScopeMiddleware:
    def __init__(self, app: Any, di: DI, register: Callable[[DI, HTTPConnection], None]) -> None:
        self._app = app
        self._di = di
        self._register = register

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        async with self._di.scope_async() as container:
            self._register(container, HTTPConnection(scope))
            scope["di"] = container
            await self._app(scope, receive, send)


def inject(key: Any) -> Any:
    def resolve(connection: HTTPConnection) -> Any:
        return connection.scope["di"].require(key)

    return Depends(resolve)
```

Register shared services once in the container and the services of one request in its scope. A route names what it needs:

```python
from typing import Annotated

from fastapi import FastAPI
from ps.di import DI, Lifetime

di = DI()
di.register(UserRepository, Lifetime.TRANSIENT).implementation(UserRepository)


def register_request(scope: DI, connection: HTTPConnection) -> None:
    scope.register(Caller).factory(Caller, connection.headers.get("x-user", ""))
    scope.register(Session).factory(open_session)


app = FastAPI()
app.add_middleware(DIScopeMiddleware, di=di, register=register_request)


@app.get("/users/{user_id}")
def get_user(user_id: int, users: Annotated[UserRepository, inject(UserRepository)]) -> str:
    return users.get(user_id)
```

* The scope opens when the request arrives and closes after the response is sent, also for a streamed response.
* A service registered in the scope is created once per request, and only when something in that request needs it.
* A singleton registered in the container is shared by all requests.
* A transient service such as `UserRepository` receives the `Session` of the request that asked for it.
* `inject(Callable[[], T])` gives the route a [lazy factory](#lazy-parameters).

# Thread Safety

All registration and resolution operations are protected by internal locks. Singleton creation uses double-checked locking so the factory is called exactly once even under concurrent access. Transient registrations produce independent instances per call with no shared mutable state.
