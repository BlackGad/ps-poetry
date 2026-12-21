import threading
from typing import Any, Callable, List, Optional

from ._enums import Lifetime, Priority


class CircularDependencyError(ValueError):
    pass


class _CreationPath(threading.local):
    def __init__(self) -> None:
        self.registrations: List[_Registration] = []


_creation_path = _CreationPath()
_lock_waits = threading.Lock()
_waiting_threads: dict[int, "_Registration"] = {}


class _Registration[T]:
    def __init__(self, name: str, lifetime: Lifetime, priority: Priority, factory: Callable[[Any], T], owner: Any) -> None:
        self.name = name
        self.lifetime = lifetime
        self.priority = priority
        self.factory = factory
        self.owner = owner
        self.instance: Optional[T] = None
        self._lock_singleton_creation = threading.Lock()
        self._creating_thread: Optional[int] = None

    def resolve(self, container: Any) -> T:
        match self.lifetime:
            case Lifetime.SINGLETON:
                if self.instance is None:
                    self._create_singleton()
                return self.instance  # type: ignore[return-value]
            case Lifetime.SCOPED:
                return container._scoped_registration(self).resolve(container)
            case Lifetime.TRANSIENT:
                return self._create(container)
            case _:
                raise ValueError("Unknown lifetime for registration.")

    def bind(self, container: Any) -> "_Registration[T]":
        return _Registration(self.name, Lifetime.SINGLETON, self.priority, self.factory, container)

    def _create_singleton(self) -> None:
        thread = threading.get_ident()
        with _lock_waits:
            if self._waits_for(thread):
                raise self._circle()
            _waiting_threads[thread] = self
        try:
            self._lock_singleton_creation.acquire()
        finally:
            with _lock_waits:
                del _waiting_threads[thread]
        try:
            self._creating_thread = thread
            if self.instance is None:
                self.instance = self._create(self.owner)
        finally:
            self._creating_thread = None
            self._lock_singleton_creation.release()

    def _create(self, container: Any) -> T:
        path = _creation_path.registrations
        if self in path:
            raise self._circle()
        path.append(self)
        try:
            return self.factory(container)
        finally:
            path.pop()

    def _waits_for(self, thread: int) -> bool:
        registration: Optional[_Registration] = self
        while registration is not None and registration._creating_thread is not None:
            if registration._creating_thread == thread:
                return True
            registration = _waiting_threads.get(registration._creating_thread)
        return False

    def _circle(self) -> CircularDependencyError:
        names = [registration.name for registration in _creation_path.registrations]
        return CircularDependencyError(f"Circular dependency: {' -> '.join([*names, self.name])}")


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

    def all(self) -> List[_Registration]:
        with self._lock_registrations_access:
            return list(self._registrations)
