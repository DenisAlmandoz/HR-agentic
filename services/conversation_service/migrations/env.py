import os

from alembic import context
from rel_database import models  # noqa: F401
from rel_database.base import Base
from sqlalchemy import engine_from_config, pool

config = context.config

url = os.environ.get(
    "HR_DATABASE_URL_SYNC", config.get_main_option("sqlalchemy.url", "")
)
if not url:
    url = "sqlite+pysqlite:///./hr_data_dev.db"
config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

_raw_tables = config.get_main_option("service_owned_tables", "")
OWNED_TABLES = {name.strip() for name in _raw_tables.split(",") if name.strip()}


def include_object(obj: object, name: str, type_: str, reflected: bool, compare_to: object) -> bool:
    del obj, reflected, compare_to
    if type_ == "table":
        return name in OWNED_TABLES
    return True


target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
