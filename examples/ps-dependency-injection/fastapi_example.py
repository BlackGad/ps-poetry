from typing import Annotated, Iterator

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ps.di import DI, Lifetime
from ps.di.fastapi import DIScopeMiddleware, inject


class Session:
    def query(self, user_id: int) -> str:
        return f"user-{user_id}"


class UserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, user_id: int) -> str:
        return self._session.query(user_id)


def open_session() -> Iterator[Session]:
    print("session opened")
    try:
        yield Session()
    finally:
        print("session closed")


def create_app(di: DI) -> FastAPI:
    app = FastAPI()
    app.add_middleware(DIScopeMiddleware, di=di)

    @app.get("/users/{user_id}")
    def get_user(user_id: int, users: Annotated[UserRepository, inject(UserRepository)]) -> str:
        return users.get(user_id)

    return app


def main() -> None:
    di = DI()
    di.register(Session, Lifetime.SCOPED).factory(open_session)
    di.register(UserRepository, Lifetime.TRANSIENT).implementation(UserRepository)

    client = TestClient(create_app(di))
    print(client.get("/users/7").json())


if __name__ == "__main__":
    main()
