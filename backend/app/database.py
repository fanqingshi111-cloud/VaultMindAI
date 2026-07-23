from sqlalchemy import Engine, create_engine, inspect, select
from sqlalchemy.orm import Session

from app.models import Base, SchemaVersion


CURRENT_SCHEMA_VERSION = 2


def make_engine(database_url: str) -> Engine:
    return create_engine(database_url)


def init_database(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        raise RuntimeError("VaultMind database migrations require SQLite")
    Base.metadata.create_all(engine)
    columns = {
        column["name"] for column in inspect(engine).get_columns("keeperhub_executions")
    }
    if "retryable" not in columns:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE keeperhub_executions "
                "ADD COLUMN retryable BOOLEAN NOT NULL DEFAULT 0"
            )
    with Session(engine) as session:
        versions = list(session.scalars(select(SchemaVersion)))
        if not versions:
            session.add(SchemaVersion(version=CURRENT_SCHEMA_VERSION))
        elif len(versions) == 1:
            versions[0].version = CURRENT_SCHEMA_VERSION
        else:
            raise RuntimeError("VaultMind database has multiple schema version rows")
        session.commit()
