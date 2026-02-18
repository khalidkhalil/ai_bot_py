from typing import Optional
import time

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine

from config import Settings
import structlog

logger = structlog.get_logger()


class SQLExecutor:
    """
    Executes validated SQL queries against PostgreSQL.
    Connection is forced read-only with statement timeout for safety.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.engine: Optional[AsyncEngine] = None
        self._init_engine()

    def _init_engine(self):
        dsn = (
            f"postgresql+asyncpg://{self.settings.DB_USERNAME}:{self.settings.DB_PASSWORD}"
            f"@{self.settings.DB_HOST}:{self.settings.DB_PORT}/{self.settings.DB_NAME}"
        )
        self.engine = create_async_engine(
            dsn,
            echo=False,
            pool_size=5,
            max_overflow=2,
            connect_args={
                "server_settings": {
                    "search_path": self.settings.DB_SCHEMA,
                    "statement_timeout": str(
                        self.settings.QUERY_TIMEOUT_SECONDS * 1000
                    ),
                    "default_transaction_read_only": "on",
                }
            },
        )

    async def execute(self, sql: str) -> list[dict]:
        """
        Execute a validated SELECT query. Connection is forced read-only.
        Returns list of row dicts, capped at MAX_RESULT_ROWS.
        """
        max_rows = self.settings.MAX_RESULT_ROWS

        # Add LIMIT if not present
        if "LIMIT" not in sql.upper():
            sql = f"{sql.rstrip(';')} LIMIT {max_rows}"
            logger.info("Added LIMIT to SQL", limit=max_rows)

        logger.info("Executing SQL query", sql_preview=sql[:300], sql_length=len(sql))
        start_time = time.time()

        try:
            async with self.engine.connect() as conn:
                logger.debug("Database connection acquired")

                result = await conn.execute(sa.text(sql))
                columns = list(result.keys())
                rows = result.fetchmany(max_rows)

                logger.debug("Query results fetched", column_count=len(columns), row_count=len(rows))

                data = []
                for row in rows:
                    row_dict = {}
                    for i, col in enumerate(columns):
                        value = row[i]
                        # Convert non-serializable types to string
                        if hasattr(value, "isoformat"):
                            value = value.isoformat()
                        elif isinstance(value, (bytes, bytearray)):
                            value = value.hex()
                        row_dict[col] = value
                    data.append(row_dict)

                duration = time.time() - start_time
                logger.info(
                    "✓ SQL query executed successfully",
                    row_count=len(data),
                    column_count=len(columns),
                    duration_ms=round(duration * 1000, 2),
                )

                return data

        except sa.exc.DBAPIError as e:
            duration = time.time() - start_time
            logger.error(
                "✗ Database error during execution",
                error=str(e),
                error_type=type(e).__name__,
                sql_preview=sql[:300],
                duration_ms=round(duration * 1000, 2),
                exc_info=True,
            )
            raise
        except Exception as e:
            duration = time.time() - start_time
            logger.error(
                "✗ Unexpected error during execution",
                error=str(e),
                error_type=type(e).__name__,
                sql_preview=sql[:300],
                duration_ms=round(duration * 1000, 2),
                exc_info=True,
            )
            raise

    async def close(self):
        """Close the database engine."""
        if self.engine:
            await self.engine.dispose()
