import threading
from typing import Any, Callable, List, Optional

from ._enums import Lifetime, Priority


class CircularDependencyError(ValueError):
    pass


class _CreationPath(threading.local):
    def __init__(self) -> None:
        self.registrations: List[_Registration] = []


_creation_path = _CreationPath()


class _Registration[T]:
    def __init__(self, name: str, lifetime: Lifetime, priority: Priority, factory: Callable[[Any], T], owner: Any) -> None:
        self.name = name
        self.lifetime = lifetime
        self.priority = priority
        self.factory = factory
        self.owner = owner
        self.instance: Optional[T] = None
        self._lock_singleton_creation = threading.Lock()

    def resolve(self, container: Any) -> T:
        match self.lifetime:
            case Lifetime.SINGLETON:
                if self.instance is None:
                    self._refuse_circle()
                    with self._lock_singleton_creation:
                        if self.instance is None:
                            self.instance = self._create(self.owner)
                return self.instance
            case Lifetime.TRANSIENT:
                self._refuse_circle()
                return self._create(container)
            case _:
                raise ValueError("Unknown lifetime for registration.")

    def _refuse_circle(self) -> None:
        path = _creation_path.registrations
        if self in path:
            names = [registration.name for registration in [*path, self]]
            raise CircularDependencyError(f"Circular dependency: {' -> '.join(names)}")

    def _create(self, container: Any) -> T:
        _creation_path.registrations.append(self)
        try:
            return self.factory(container)
        finally:
            _creation_path.registrations.pop()


class _Registrations:
    def __init__(self) -> None:
        self._registrations: List[_Registration] = []
        self._lock_registrations_access = threading.Lock()

    def add_registration(self, registration: _Registration) -> None:
        with self._lock_registrations_access:
            insert_pos = 0
            for i, existing in enumerate(self._registrations):
                if registration.priority >= existing.priority:
                    insert_pos = i
                    break
                insert_pos = i + 1
            self._registrations.insert(insert_pos, registration)

    def first(self) -> _Registration:
        with self._lock_registrations_access:
            return self._registrations[0]

    def all(self) -> List[_Registration]:
        with self._lock_registrations_access:
            return list(self._registrations)
