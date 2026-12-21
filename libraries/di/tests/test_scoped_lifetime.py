import asyncio
import threading
from typing import Iterator, List

import pytest

from ps.di import DI, Lifetime

from .conftest import Counter, DependentService, Service


def test_scoped_is_shared_inside_a_scope_only():
    di = DI()
    di.register(Counter, Lifetime.SCOPED).implementation(Counter)

    with di.scope() as first, di.scope() as second:
        assert first.resolve(Counter) is first.resolve(Counter)
        assert first.resolve(Counter) is not second.resolve(Counter)
        assert di.resolve(Counter) is not first.resolve(Counter)


def test_transient_and_scoped_use_the_asking_scope():
    di = DI()
    di.register(Service, Lifetime.SCOPED).factory(Service, "s")
    di.register(DependentService, Lifetime.TRANSIENT).implementation(DependentService)

    with di.scope() as scoped:
        first, second = scoped.require(DependentService), scoped.require(DependentService)

        assert first is not second
        assert first.service is second.service is scoped.resolve(Service)


def test_singleton_does_not_see_the_asking_scope():
    di = DI()
    di.register(Service).factory(Service, "root")
    di.register(DependentService).implementation(DependentService)

    with di.scope() as scoped:
        scoped.register(Service).factory(Service, "scoped")

        assert scoped.require(DependentService).service.name == "root"


class Log:
    def __init__(self) -> None:
        self.lines: List[str] = []


def open_service(log: Log) -> Iterator[Service]:
    log.lines.append("open service")
    try:
        yield Service("s")
    except KeyError:
        log.lines.append("saw error")
        raise
    finally:
        log.lines.append("close service")


def open_dependent(service: Service, log: Log) -> Iterator[DependentService]:
    log.lines.append("open dependent")
    yield DependentService(service)
    log.lines.append("close dependent")


def resource_container(log: Log) -> DI:
    di = DI()
    di.register(Log).factory(lambda: log)
    di.register(Service, Lifetime.SCOPED).factory(open_service)
    di.register(DependentService, Lifetime.SCOPED).factory(open_dependent)
    return di


def test_scope_closes_what_it_created_in_reverse_order():
    log = Log()
    di = resource_container(log)

    with di.scope() as scoped:
        assert scoped.require(DependentService).service is scoped.resolve(Service)

    assert log.lines == ["open service", "open dependent", "close dependent", "close service"]


def test_scope_closes_nothing_that_was_not_created():
    log = Log()

    with resource_container(log).scope():
        pass

    assert log.lines == []


def test_scope_does_not_close_a_parent_singleton():
    log = Log()
    di = DI()
    di.register(Log).factory(lambda: log)
    di.register(Service).factory(open_service)

    with di:
        with di.scope() as scoped:
            scoped.resolve(Service)
        assert log.lines == ["open service"]

    assert log.lines == ["open service", "close service"]


def test_resource_sees_the_error_and_the_error_leaves_the_scope():
    log = Log()

    def use() -> None:
        with resource_container(log).scope() as scoped:
            scoped.resolve(Service)
            raise KeyError

    with pytest.raises(KeyError):
        use()

    assert log.lines == ["open service", "saw error", "close service"]


def test_async_scope_closes_outside_the_event_loop_thread():
    threads: List[int] = []

    def open_counter() -> Iterator[Counter]:
        yield Counter()
        threads.append(threading.get_ident())

    di = DI()
    di.register(Counter, Lifetime.SCOPED).factory(open_counter)

    async def use() -> int:
        async with di.scope_async() as scoped:
            scoped.require(Counter)
        return threading.get_ident()

    loop_thread = asyncio.run(use())

    assert len(threads) == 1
    assert threads[0] != loop_thread


def test_async_scope_passes_the_error_to_resources():
    log = Log()

    async def use() -> None:
        async with resource_container(log).scope_async() as scoped:
            scoped.resolve(Service)
            raise KeyError

    with pytest.raises(KeyError):
        asyncio.run(use())

    assert log.lines == ["open service", "saw error", "close service"]
