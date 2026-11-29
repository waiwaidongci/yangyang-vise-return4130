from sqlalchemy import inspect, text

from src.config.database import Base, engine
from src.models import account, audit, correction, dataset, review, run, transfer  # noqa: F401

# Columns added after the initial snapshot, for databases created before them.
_ADDITIONS = {
    'datasets': {
        'epoch': 'ALTER TABLE datasets ADD COLUMN epoch INTEGER NOT NULL DEFAULT 0',
    },
    'analysis_runs': {
        'epoch': 'ALTER TABLE analysis_runs ADD COLUMN epoch INTEGER',
        'provisional': 'ALTER TABLE analysis_runs ADD COLUMN provisional BOOLEAN NOT NULL DEFAULT FALSE',
    },
}


def bootstrap():
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        existing = {
            table: {column['name'] for column in inspect(connection).get_columns(table)}
            for table in _ADDITIONS
        }
        for table, columns in _ADDITIONS.items():
            for column, statement in columns.items():
                if column not in existing[table]:
                    connection.execute(text(statement))
