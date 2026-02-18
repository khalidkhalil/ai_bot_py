"""
pgvector database layer for RAG embeddings.
Manages the ai_schema.embeddings table with vector similarity search and BM25 full-text search.
"""

import json
from typing import Optional

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine

from config import Settings
import structlog

logger = structlog.get_logger()


class VectorStore:
    """
    Manages pgvector embeddings table in ai_schema.
    Supports cosine similarity search and BM25 full-text search.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.ai_schema = settings.AI_DB_SCHEMA  # "ai_schema"
        self.dimension = settings.EMBEDDING_DIMENSION  # 1024
        self.engine: Optional[AsyncEngine] = None

    async def initialize(self):
        """Create async engine and ensure schema/tables exist."""
        dsn = (
            f"postgresql+asyncpg://{self.settings.DB_USERNAME}:{self.settings.DB_PASSWORD}"
            f"@{self.settings.DB_HOST}:{self.settings.DB_PORT}/{self.settings.DB_NAME}"
        )
        self.engine = create_async_engine(dsn, echo=False, pool_size=3, max_overflow=2)
        await self._ensure_tables()
        logger.info("VectorStore initialized", schema=self.ai_schema)

    async def _ensure_tables(self):
        """Create ai_schema, pgvector extension, embeddings table, and indexes."""
        # DDL statements that require AUTOCOMMIT
        ddl_statements = [
            f"CREATE SCHEMA IF NOT EXISTS {self.ai_schema}",
            "CREATE EXTENSION IF NOT EXISTS vector",
        ]

        # Run DDL with autocommit (CREATE EXTENSION can't run inside a transaction)
        for stmt in ddl_statements:
            async with self.engine.connect() as conn:
                await conn.execution_options(isolation_level="AUTOCOMMIT")
                try:
                    await conn.execute(sa.text(stmt))
                except Exception as e:
                    logger.warning("DDL statement warning", statement=stmt, error=str(e))

        # Create table and indexes (can run in a transaction)
        async with self.engine.begin() as conn:
            await conn.execute(sa.text(f"""
                CREATE TABLE IF NOT EXISTS {self.ai_schema}.embeddings (
                    id SERIAL PRIMARY KEY,
                    content TEXT NOT NULL,
                    chunk_type VARCHAR(50) NOT NULL,
                    metadata JSONB DEFAULT '{{}}'::jsonb,
                    embedding vector({self.dimension}),
                    tsv tsvector,
                    created_at TIMESTAMP DEFAULT NOW()
                )
            """))

            # tsvector trigger for automatic full-text indexing
            await conn.execute(sa.text(f"""
                CREATE OR REPLACE FUNCTION {self.ai_schema}.embeddings_tsv_update()
                RETURNS trigger AS $$
                BEGIN
                    NEW.tsv := to_tsvector('english', COALESCE(NEW.content, ''));
                    RETURN NEW;
                END;
                $$ LANGUAGE plpgsql
            """))

            # Check if trigger exists before creating
            result = await conn.execute(sa.text(f"""
                SELECT 1 FROM pg_trigger
                WHERE tgname = 'trg_embeddings_tsv'
                AND tgrelid = '{self.ai_schema}.embeddings'::regclass
            """))
            if not result.fetchone():
                await conn.execute(sa.text(f"""
                    CREATE TRIGGER trg_embeddings_tsv
                    BEFORE INSERT OR UPDATE ON {self.ai_schema}.embeddings
                    FOR EACH ROW EXECUTE FUNCTION {self.ai_schema}.embeddings_tsv_update()
                """))

            # HNSW index for vector similarity (works on empty tables)
            await conn.execute(sa.text(f"""
                CREATE INDEX IF NOT EXISTS idx_embeddings_hnsw
                ON {self.ai_schema}.embeddings
                USING hnsw (embedding vector_cosine_ops)
            """))

            # GIN index for full-text search
            await conn.execute(sa.text(f"""
                CREATE INDEX IF NOT EXISTS idx_embeddings_tsv
                ON {self.ai_schema}.embeddings USING gin (tsv)
            """))

            # Index on chunk_type for filtered queries
            await conn.execute(sa.text(f"""
                CREATE INDEX IF NOT EXISTS idx_embeddings_chunk_type
                ON {self.ai_schema}.embeddings (chunk_type)
            """))

        logger.info("Database tables and indexes ensured")

    async def upsert_chunks(self, chunks: list[dict]):
        """
        Bulk insert chunks into the embeddings table.
        Each chunk: {"content": str, "chunk_type": str, "metadata": dict, "embedding": list[float]}
        """
        if not chunks:
            return

        async with self.engine.begin() as conn:
            for chunk in chunks:
                embedding_str = "[" + ",".join(str(v) for v in chunk["embedding"]) + "]"
                metadata_str = json.dumps(chunk.get("metadata", {}))

                await conn.execute(
                    sa.text(f"""
                        INSERT INTO {self.ai_schema}.embeddings
                            (content, chunk_type, metadata, embedding)
                        VALUES
                            (:content, :chunk_type, :metadata::jsonb, :embedding::vector)
                    """),
                    {
                        "content": chunk["content"],
                        "chunk_type": chunk["chunk_type"],
                        "metadata": metadata_str,
                        "embedding": embedding_str,
                    },
                )

        logger.info("Chunks inserted", count=len(chunks))

    async def delete_by_type(self, chunk_type: str):
        """Delete all chunks of a given type."""
        async with self.engine.begin() as conn:
            result = await conn.execute(
                sa.text(f"DELETE FROM {self.ai_schema}.embeddings WHERE chunk_type = :type"),
                {"type": chunk_type},
            )
            logger.info("Chunks deleted", chunk_type=chunk_type, count=result.rowcount)

    async def cosine_search(
        self,
        query_embedding: list[float],
        chunk_types: list[str],
        top_k: int = 10,
    ) -> list[dict]:
        """
        Vector similarity search using cosine distance.
        Returns chunks sorted by similarity (highest first).
        """
        embedding_str = "[" + ",".join(str(v) for v in query_embedding) + "]"

        async with self.engine.connect() as conn:
            result = await conn.execute(
                sa.text(f"""
                    SELECT content, chunk_type, metadata,
                           1 - (embedding <=> :query_vec::vector) AS score
                    FROM {self.ai_schema}.embeddings
                    WHERE chunk_type = ANY(:types)
                    ORDER BY embedding <=> :query_vec::vector
                    LIMIT :top_k
                """),
                {
                    "query_vec": embedding_str,
                    "types": chunk_types,
                    "top_k": top_k,
                },
            )
            rows = result.fetchall()

        return [
            {
                "content": row[0],
                "chunk_type": row[1],
                "metadata": row[2] if isinstance(row[2], dict) else json.loads(row[2]) if row[2] else {},
                "score": float(row[3]),
            }
            for row in rows
        ]

    async def bm25_search(
        self,
        query_text: str,
        chunk_types: list[str],
        top_k: int = 10,
    ) -> list[dict]:
        """
        Full-text search using PostgreSQL tsvector/tsquery with ranking.
        Returns chunks sorted by BM25-style relevance score.
        """
        async with self.engine.connect() as conn:
            result = await conn.execute(
                sa.text(f"""
                    SELECT content, chunk_type, metadata,
                           ts_rank_cd(tsv, plainto_tsquery('english', :query)) AS score
                    FROM {self.ai_schema}.embeddings
                    WHERE tsv @@ plainto_tsquery('english', :query)
                      AND chunk_type = ANY(:types)
                    ORDER BY score DESC
                    LIMIT :top_k
                """),
                {
                    "query": query_text,
                    "types": chunk_types,
                    "top_k": top_k,
                },
            )
            rows = result.fetchall()

        return [
            {
                "content": row[0],
                "chunk_type": row[1],
                "metadata": row[2] if isinstance(row[2], dict) else json.loads(row[2]) if row[2] else {},
                "score": float(row[3]),
            }
            for row in rows
        ]

    async def get_chunk_count(self) -> int:
        """Return total number of chunks in the embeddings table."""
        try:
            async with self.engine.connect() as conn:
                result = await conn.execute(
                    sa.text(f"SELECT COUNT(*) FROM {self.ai_schema}.embeddings")
                )
                return result.scalar() or 0
        except Exception:
            return 0

    async def get_all_by_type(self, chunk_type: str) -> list[dict]:
        """Get all chunks of a given type (used as fallback for small sets like rules/examples)."""
        async with self.engine.connect() as conn:
            result = await conn.execute(
                sa.text(f"""
                    SELECT content, chunk_type, metadata
                    FROM {self.ai_schema}.embeddings
                    WHERE chunk_type = :type
                    ORDER BY id
                """),
                {"type": chunk_type},
            )
            rows = result.fetchall()

        return [
            {
                "content": row[0],
                "chunk_type": row[1],
                "metadata": row[2] if isinstance(row[2], dict) else json.loads(row[2]) if row[2] else {},
            }
            for row in rows
        ]

    async def close(self):
        """Dispose the database engine."""
        if self.engine:
            await self.engine.dispose()
            logger.info("VectorStore closed")
