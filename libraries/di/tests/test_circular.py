import threading
from typing import List

import pytest

from ps.di import CircularDependencyError, DI, Lifetime


class Left:
    def __init__(self, right: "Right") -> None:
        self.right = right


class Right:
    def __init__(self, left: Left) -> None:
        self.left = left


@pytest.mark.parametrize("lifetime", [Lifetime.SINGLETON, Lifetime.TRANSIENT, Lifetime.SCOPED])
def test_circle_raises_with_its_path(lifetime: Lifetime):
    di = DI()
    di.register(Left, lifetime).implementation(Left)
    di.register(Right, lifetime).implementation(Right)

    with pytest.raises(CircularDependencyError, match="Left -> Right -> Left"):
        di.resolve(Left)


def test_container_works_after_a_circle():
    di = DI()
    di.register(Left).implementation(Left)
    di.register(Right).implementation(Right)
    with pytest.raises(CircularDependencyError):
        di.resolve(Left)

    di.register(Right).factory(lambda: object.__new__(Right))

    assert di.resolve(Left) is not None


def test_circle_entered_from_two_threads_does_not_hang():
    di = DI()
    both_started = threading.Barrier(2, timeout=5)
    errors: List[Exception] = []

    def create_left() -> Left:
        both_started.wait()
        return Left(di.require(Right))

    def create_right() -> Right:
        both_started.wait()
        return Right(di.require(Left))

    di.register(Left).factory(create_left)
    di.register(Right).factory(create_right)

    def resolve(cls: type) -> None:
        try:
            di.resolve(cls)
        except (CircularDependencyError, threading.BrokenBarrierError) as error:
            errors.append(error)

    threads = [threading.Thread(target=resolve, args=(cls,), daemon=True) for cls in (Left, Right)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert not any(thread.is_alive() for thread in threads)
    assert any(isinstance(error, CircularDependencyError) for error in errors)
