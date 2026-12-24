from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from stockme import closing_prices, models  # noqa: F401  (registers the tables)
from stockme.config import get_settings
from stockme.db import Base
from stockme.markets import models as market_models  # noqa: F401
from stockme.sources import models as source_models  # noqa: F401

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

url = config.attributes.get("url") or get_settings().sqlalchemy_url()
engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
