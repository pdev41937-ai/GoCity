from alembic import context
from backend.database import DATABASE_URL, Base, engine
from backend import models


def migrations(connection=None):
    options = {"target_metadata": Base.metadata}
    if connection is None:
        options.update(url=DATABASE_URL, literal_binds=True)
    else:
        options["connection"] = connection
    context.configure(**options)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    migrations()
else:
    with engine.connect() as connection:
        migrations(connection)
