import asyncio
import inspect
import threading
from collections.abc import Callable as AbstractCallable
from contextlib import ExitStack, asynccontextmanager, contextmanager
from types import TracebackType, UnionType
from typing import (
    Any,
    AsyncIterator,
    Callable,
    Iterator,
    List,
    Optional,
    Self,
    Type,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    overload,
)

from ._enums import Lifetime, Priority
from ._registration import _Registration, _Registrations

T = TypeVar("T")
R = TypeVar("R")


class _Sentinel:
    def __repr__(self) -> str:
        return "REQUIRED"


REQUIRED: _Sentinel = _Sentinel()


class Binding[T]:
    def __init__(self, di: "DI", cls: Type[T], lifetime: Lifetime, priority: Priority) -> None:
        self._di = di
        self._cls = cls
        self._lifetime = lifetime
        self._priority = priority

    def implementation(self, impl: Type[T]) -> None:
        self._register(lambda container: container.spawn(impl))

    def factory(self, factory: Callable[..., T] | Callable[..., Iterator[T]], *args: Any, **kwargs: Any) -> None:
        explicit: dict[str, Any] = dict(kwargs)
        if args:
            sig = inspect.signature(factory)
            params = list(sig.parameters.values())
            explicit = {p.name: v for p, v in zip(params, args, strict=False)} | explicit

        def resolve_kwargs(container: DI) -> dict[str, Any]:
            return container._resolve_kwargs(factory, skip_self=False, explicit_kwargs=explicit)

        if inspect.isgeneratorfunction(factory):
            resource = contextmanager(factory)
            self._register(lambda container: container._resources.enter_context(resource(**resolve_kwargs(container))))
        else:
            create = cast(Callable[..., T], factory)
            self._register(lambda container: create(**resolve_kwargs(container)))

    def _register(self, create: Callable[["DI"], T]) -> None:
        self._di._register(self._cls, _Registration(getattr(self._cls, "__name__", str(self._cls)), self._lifetime, self._priority, create, self._di))


class DI:
    def __init__(self) -> None:
        self._registry: dict[Type, _Registrations] = {}
        self._lock_registry_access = threading.Lock()
        self._signature_cache: dict[Any, inspect.Signature] = {}
        self._type_name_cache: dict[str, Type] = {}
        self._scoped_registrations: dict[_Registration, _Registration] = {}
        self._resources = ExitStack()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: Optional[Type[BaseException]], exc: Optional[BaseException], traceback: Optional[TracebackType]) -> None:
        with self._lock_registry_access:
            self._registry.clear()
            self._scoped_registrations.clear()
        self._signature_cache.clear()
        self._type_name_cache.clear()
        self._resources.__exit__(exc_type, exc, traceback)

    def register(self, cls: Type[T] | str, lifetime: Lifetime = Lifetime.SINGLETON, priority: Priority = Priority.LOW) -> Binding[T]:
        resolved_cls = cast(Type[T], self._resolve_type(cls)) if isinstance(cls, str) else cls
        return Binding(self, resolved_cls, lifetime=lifetime, priority=priority)

    def resolve(self, key: Type[T] | str) -> Optional[T]:
        registrations = self._find_registrations(self._resolve_type(key))
        return registrations[0].resolve(self) if registrations else None

    def resolve_many(self, key: Type[T] | str) -> List[T]:
        return [registration.resolve(self) for registration in self._find_registrations(self._resolve_type(key))]

    @overload
    def require(self, key: Type[T]) -> T: ...

    @overload
    def require(self, key: Any) -> Any: ...

    def require(self, key: Any) -> Any:
        found, value = self._try_resolve_annotation(key, False, None)
        if not found:
            raise ValueError(f"Cannot resolve required dependency {key}")
        return value

    def spawn(self, cls: Type[T], *args: Any, **kwargs: Any) -> T:
        fn = cls.__init__
        if args:
            if fn not in self._signature_cache:
                self._signature_cache[fn] = inspect.signature(fn)
            params = list(self._signature_cache[fn].parameters.values())[1:]
            kwargs = {p.name: v for p, v in zip(params, args, strict=False)} | kwargs
        return cls(**self._resolve_kwargs(fn, skip_self=True, explicit_kwargs=kwargs))

    def satisfy(self, fn: Callable[..., R], **kwargs: Any) -> Callable[..., R]:
        resolved_kwargs = self._resolve_kwargs(fn, skip_self=False, explicit_kwargs=kwargs)

        def wrapper(**override: Any) -> R:
            return fn(**resolved_kwargs | override)

        return wrapper

    def scope(self) -> "DI":
        return _ScopedDI(self)

    @asynccontextmanager
    async def scope_async(self) -> AsyncIterator["DI"]:
        scoped = self.scope()
        try:
            yield scoped
        except BaseException as error:
            await asyncio.to_thread(scoped.__exit__, type(error), error, error.__traceback__)
            raise
        await asyncio.to_thread(scoped.__exit__, None, None, None)

    def _register(self, cls: Type[T], registration: _Registration[T]) -> None:
        with self._lock_registry_access:
            registrations = self._registry.setdefault(cls, _Registrations())
        registrations.add_registration(registration)

    def _find_registrations(self, cls: Type[T]) -> List[_Registration[T]]:
        with self._lock_registry_access:
            registrations = self._registry.get(cls)
        return registrations.all() if registrations is not None else []

    def _scoped_registration(self, registration: _Registration[T]) -> _Registration[T]:
        with self._lock_registry_access:
            if registration not in self._scoped_registrations:
                self._scoped_registrations[registration] = registration.bind(self)
            return self._scoped_registrations[registration]

    def _resolve_type(self, key: Type[T] | str) -> Type[T]:
        if isinstance(key, str):
            if key not in self._type_name_cache:
                found = next((t for t in self._registry if t.__name__ == key), None)
                if found is None:
                    raise ValueError(f"Cannot resolve type from string '{key}' - no matching type registered")
                self._type_name_cache[key] = found
            return self._type_name_cache[key]
        return key

    def _normalize_name(self, name: str) -> str:
        return name.casefold().replace("_", "")

    def _find_type_by_name(self, normalized: str) -> Optional[Type]:
        with self._lock_registry_access:
            return next(
                (t for t in self._registry if self._normalize_name(getattr(t, "__name__", "")) == normalized),
                None
            )

    def _try_resolve_by_name(self, param_name: str, has_default: bool, default: Any) -> tuple[bool, Any]:
        normalized = self._normalize_name(param_name)
        matched_type = self._find_type_by_name(normalized)
        if matched_type is not None:
            resolved = self.resolve(matched_type)
            if resolved is not None:
                return True, resolved
        if has_default:
            return True, default
        return False, None

    def _try_resolve_annotation(self, annotation: Any, has_default: bool, default: Any) -> tuple[bool, Any]:
        if annotation is DI or (isinstance(annotation, type) and issubclass(annotation, DI)):
            return True, self

        origin = get_origin(annotation)

        if origin is list:
            type_args = get_args(annotation)
            return True, self.resolve_many(type_args[0]) if type_args else []

        if origin is AbstractCallable:
            return self._try_resolve_lazy(annotation, has_default, default)

        if origin in (Union, UnionType):
            type_args = get_args(annotation)
            if type(None) in type_args:
                non_none_type = next(t for t in type_args if t is not type(None))
                if get_origin(non_none_type) is AbstractCallable:
                    return self._try_resolve_lazy(non_none_type, True, default if has_default else None)
                resolved = self.resolve(non_none_type)
                if resolved is not None:
                    return True, resolved
                return True, default if has_default else None

        resolved = self.resolve(annotation)
        if resolved is not None:
            return True, resolved
        if has_default:
            return True, default
        return False, None

    def _try_resolve_lazy(self, annotation: Any, has_default: bool, default: Any) -> tuple[bool, Any]:
        registered = self.resolve(annotation)
        if registered is not None:
            return True, registered

        signature = get_args(annotation)
        result: Any = signature[1] if signature and signature[0] == [] else None
        if self._find_registrations(result):
            def create() -> Any:
                instance = self.resolve(result)
                if instance is None:
                    raise ValueError(f"Cannot resolve lazy dependency {result}: it is no longer registered")
                return instance

            return True, create
        return has_default, default

    def _resolve_kwargs(self, fn: Callable, skip_self: bool, explicit_kwargs: dict[str, Any]) -> dict[str, Any]:
        if fn not in self._signature_cache:
            self._signature_cache[fn] = inspect.signature(fn)
        sig = self._signature_cache[fn]

        hints_target = fn.__init__ if isinstance(fn, type) else fn
        try:
            type_hints = get_type_hints(hints_target)
        except Exception:
            type_hints = {}

        required_params = {k for k, v in explicit_kwargs.items() if v is REQUIRED}
        final_kwargs = {k: explicit_kwargs[k] for k in explicit_kwargs.keys() - required_params}
        params = list(sig.parameters.values())[1 if skip_self else 0:]

        for param in params:
            if param.name in final_kwargs or param.name in required_params:
                continue

            annotation = type_hints.get(param.name, param.annotation)
            has_default = param.default != inspect.Parameter.empty

            if annotation == inspect.Parameter.empty:
                found, value = self._try_resolve_by_name(param.name, has_default, param.default)
                if found:
                    final_kwargs[param.name] = value
                continue

            found, value = self._try_resolve_annotation(annotation, has_default, param.default)
            if not found:
                raise ValueError(f"Cannot resolve required dependency {annotation} for parameter {param.name}")
            final_kwargs[param.name] = value

        return final_kwargs


class _ScopedDI(DI):
    def __init__(self, parent: DI) -> None:
        super().__init__()
        self._parent = parent

    def _find_registrations(self, cls: Type[T]) -> List[_Registration[T]]:
        return super()._find_registrations(cls) + self._parent._find_registrations(cls)

    def _resolve_type(self, key: Type[T] | str) -> Type[T]:
        if isinstance(key, str):
            if key not in self._type_name_cache:
                found = next((t for t in self._registry if t.__name__ == key), None)
                if found is None:
                    return self._parent._resolve_type(key)
                self._type_name_cache[key] = found
            return self._type_name_cache[key]
        return key

    def _find_type_by_name(self, normalized: str) -> Optional[Type]:
        matched = super()._find_type_by_name(normalized)
        if matched is not None:
            return matched
        return self._parent._find_type_by_name(normalized)
