"""
Embedding generation using BAAI/bge-large-en-v1.5 from Hugging Face.
Uses sentence-transformers library.

Generates 1024-dim normalized embeddings for schema chunks, business rules, and SQL examples.
Stores embeddings in pgvector table (ai_schema.embeddings).
"""

import asyncio
from functools import partial

from sentence_transformers import SentenceTransformer

from config import Settings
import structlog

logger = structlog.get_logger()


class Embedder:
    """
    Generates embeddings using BAAI/bge-large-en-v1.5.
    1024-dimensional normalized vectors for semantic search.

    All inference runs in a thread executor to avoid blocking the async event loop.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.model_name = settings.EMBEDDING_MODEL  # "BAAI/bge-large-en-v1.5"
        self.dimension = settings.EMBEDDING_DIMENSION  # 1024
        self.model: SentenceTransformer | None = None

    async def initialize(self):
        """Load the embedding model. Called on service startup."""
        logger.info("Loading embedding model...", model=self.model_name)
        loop = asyncio.get_event_loop()
        self.model = await loop.run_in_executor(
            None, partial(SentenceTransformer, self.model_name)
        )
        logger.info(
            "Embedding model loaded",
            model=self.model_name,
            dimension=self.model.get_sentence_embedding_dimension(),
        )

    async def embed(self, text: str) -> list[float]:
        """Generate embedding vector for a single text."""
        loop = asyncio.get_event_loop()
        embedding = await loop.run_in_executor(
            None,
            partial(self.model.encode, text, normalize_embeddings=True),
        )
        return embedding.tolist()

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple texts in batch."""
        if not texts:
            return []
        loop = asyncio.get_event_loop()
        embeddings = await loop.run_in_executor(
            None,
            partial(
                self.model.encode,
                texts,
                normalize_embeddings=True,
                batch_size=32,
                show_progress_bar=True,
            ),
        )
        return [e.tolist() for e in embeddings]
