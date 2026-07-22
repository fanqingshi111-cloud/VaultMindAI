from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, SchemaVersion


def make_engine(database_url: str) -> Engine:
    return create_engine(database_url)


def init_database(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        if session.scalar(select(SchemaVersion.version).limit(1)) is None:
            session.add(SchemaVersion(version=1))
            session.commit()
