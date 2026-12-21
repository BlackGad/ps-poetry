from typing import Callable, List, Optional

import pytest

from ps.di import DI, Lifetime

from .conftest import Counter, Service


class LazyUser:
    def __init__(self, service: Callable[[], Service]) -> None:
        self.service = service


class Parent:
    def __init__(self, child: "Child") -> None:
        self.child = child


class Child:
    def __init__(self, parent: Callable[[], Parent]) -> None:
        self.parent = parent


def test_lazy_parameter_creates_on_first_call():
    di = DI()
    created: List[str] = []

    def create_service() -> Service:
        created.append("service")
        return Service("s")

    di.register(Service).factory(create_service)

    user = di.spawn(LazyUser)
    assert created == []

    assert user.service() is user.service()
    assert created == ["service"]


def test_lazy_parameter_creates_each_time_for_transient():
    di = DI()
    di.register(Service, Lifetime.TRANSIENT).factory(Service, "s")

    user = di.spawn(LazyUser)

    assert user.service() is not user.service()


def test_lazy_parameter_breaks_a_circle():
    di = DI()
    di.register(Parent).implementation(Parent)
    di.register(Child).implementation(Child)

    parent = di.require(Parent)

    assert parent.child.parent() is parent


def test_lazy_parameter_raises_early_when_not_registered():
    with pytest.raises(ValueError, match="Cannot resolve required dependency"):
        DI().spawn(LazyUser)


def test_optional_lazy_parameter():
    class User:
        def __init__(self, counter: Optional[Callable[[], Counter]] = None) -> None:
            self.counter = counter

    di = DI()
    assert di.spawn(User).counter is None

    di.register(Counter).implementation(Counter)
    counter = di.spawn(User).counter

    assert counter is not None
    assert counter() is di.resolve(Counter)


def test_callback_parameter_keeps_its_default():
    def ignore() -> None:
        pass

    class User:
        def __init__(self, on_done: Callable[[], None] = ignore) -> None:
            self.on_done = on_done

    assert DI().spawn(User).on_done is ignore


def test_lazy_parameter_fails_after_its_scope_ends():
    di = DI()
    with di.scope() as scoped:
        scoped.register(Service).factory(Service, "s")
        user = scoped.spawn(LazyUser)

    with pytest.raises(ValueError, match="no longer registered"):
        user.service()


def test_new_style_optional():
    class User:
        def __init__(self, service: Service | None, counter: Counter | None = None) -> None:
            self.service = service
            self.counter = counter

    di = DI()
    di.register(Service).factory(Service, "s")
    user = di.spawn(User)

    assert user.service is di.resolve(Service)
    assert user.counter is None
