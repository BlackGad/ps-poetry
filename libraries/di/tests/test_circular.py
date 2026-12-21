import pytest

from ps.di import CircularDependencyError, DI, Lifetime


class Left:
    def __init__(self, right: "Right") -> None:
        self.right = right


class Right:
    def __init__(self, left: Left) -> None:
        self.left = left


@pytest.mark.parametrize("lifetime", [Lifetime.SINGLETON, Lifetime.TRANSIENT])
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
