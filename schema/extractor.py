import json
from typing import Optional

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine

from config import Settings
import structlog

logger = structlog.get_logger()


class SchemaExtractor:
    """
    Extracts database schema from PostgreSQL information_schema.
    Builds structured JSON representation per table for RAG indexing and SQL generation.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.schema_name = settings.DB_SCHEMA  # "madar_schema"
        self.engine: Optional[AsyncEngine] = None
        self.schema_json: list[dict] = []

    async def initialize(self):
        """Create async DB engine and do initial schema extraction."""
        dsn = (
            f"postgresql+asyncpg://{self.settings.DB_USERNAME}:{self.settings.DB_PASSWORD}"
            f"@{self.settings.DB_HOST}:{self.settings.DB_PORT}/{self.settings.DB_NAME}"
        )
        self.engine = create_async_engine(dsn, echo=False)
        await self.refresh()

    async def close(self):
        """Close the database engine."""
        if self.engine:
            await self.engine.dispose()

    async def refresh(self) -> int:
        """
        Extract full schema from PostgreSQL information_schema.
        Returns count of tables extracted.
        """
        print(f">>> Connecting to database: {self.settings.DB_HOST}:{self.settings.DB_PORT}/{self.settings.DB_NAME}", flush=True)
        async with self.engine.connect() as conn:
            tables = await self._get_tables(conn)
            print(f">>> Found {len(tables)} tables in schema '{self.schema_name}'", flush=True)
            self.schema_json = []
            for i, table in enumerate(tables, 1):
                print(f">>> [{i}/{len(tables)}] Processing table: {table}", flush=True)
                table_info = await self._get_table_info(conn, table)
                self.schema_json.append(table_info)

        logger.info("Schema extracted", table_count=len(self.schema_json))
        print(f">>> ✓ Schema extraction complete! Total tables: {len(self.schema_json)}", flush=True)
        return len(self.schema_json)

    async def _get_tables(self, conn) -> list[str]:
        """Get all base tables in the schema."""
        result = await conn.execute(
            sa.text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = :schema AND table_type = 'BASE TABLE' "
                "ORDER BY table_name"
            ),
            {"schema": self.schema_name},
        )
        return [row[0] for row in result.fetchall()]

    async def _get_table_info(self, conn, table_name: str) -> dict:
        """Get complete info for a single table: columns, PKs, FKs."""
        # Columns
        cols_result = await conn.execute(
            sa.text("""
                SELECT column_name, data_type, is_nullable, column_default,
                       character_maximum_length, udt_name
                FROM information_schema.columns
                WHERE table_schema = :schema AND table_name = :table
                ORDER BY ordinal_position
            """),
            {"schema": self.schema_name, "table": table_name},
        )
        columns = [
            {
                "name": row[0],
                "type": row[1],
                "nullable": row[2] == "YES",
                "default": row[3],
                "max_length": row[4],
                "udt_name": row[5],
            }
            for row in cols_result.fetchall()
        ]

        # Primary keys
        pk_result = await conn.execute(
            sa.text("""
                SELECT kcu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                    ON tc.constraint_name = kcu.constraint_name
                    AND tc.table_schema = kcu.table_schema
                WHERE tc.constraint_type = 'PRIMARY KEY'
                    AND tc.table_schema = :schema
                    AND tc.table_name = :table
            """),
            {"schema": self.schema_name, "table": table_name},
        )
        pk_columns = [row[0] for row in pk_result.fetchall()]

        # Foreign keys
        fk_result = await conn.execute(
            sa.text("""
                SELECT kcu.column_name,
                       ccu.table_name AS ref_table,
                       ccu.column_name AS ref_column
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                    ON tc.constraint_name = kcu.constraint_name
                    AND tc.table_schema = kcu.table_schema
                JOIN information_schema.constraint_column_usage ccu
                    ON tc.constraint_name = ccu.constraint_name
                    AND tc.table_schema = ccu.table_schema
                WHERE tc.constraint_type = 'FOREIGN KEY'
                    AND tc.table_schema = :schema
                    AND tc.table_name = :table
            """),
            {"schema": self.schema_name, "table": table_name},
        )
        foreign_keys = [
            {
                "column": row[0],
                "references_table": row[1],
                "references_column": row[2],
            }
            for row in fk_result.fetchall()
        ]

        # Mark PK columns
        for col in columns:
            col["pk"] = col["name"] in pk_columns

        return {
            "table": table_name,
            "columns": columns,
            "foreign_keys": foreign_keys,
        }

    def get_schema_chunks(self) -> list[dict]:
        """Return schema as per-table chunks for RAG indexing."""
        return self.schema_json

    def get_schema_text(self, table_name: str) -> str:
        """Get human-readable schema text for a specific table."""
        for table in self.schema_json:
            if table["table"] == table_name:
                return json.dumps(table, indent=2)
        return ""

    def get_all_schema_text(self) -> str:
        """Get full schema as text (used in Phase 1 before RAG is ready)."""
        return json.dumps(self.schema_json, indent=2)

    def get_tables_summary(self) -> str:
        """Get a compact summary of all tables and their columns."""
        lines = []
        for table in self.schema_json:
            col_names = [c["name"] for c in table["columns"]]
            fk_info = [
                f"{fk['column']}->{fk['references_table']}.{fk['references_column']}"
                for fk in table["foreign_keys"]
            ]
            line = f"Table: {table['table']} | Columns: {', '.join(col_names)}"
            if fk_info:
                line += f" | FKs: {', '.join(fk_info)}"
            lines.append(line)
        return "\n".join(lines)
