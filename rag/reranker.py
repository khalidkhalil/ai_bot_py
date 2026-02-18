"""
Cross-encoder reranking using ms-marco-MiniLM-L-6-v2 from Hugging Face.

Cross-encoders are more accurate than bi-encoders for reranking
because they see both query and document together.
"""

import asyncio
from functools import partial

from sentence_transformers import CrossEncoder

from config import Settings
import structlog

logger = structlog.get_logger()


class Reranker:
    """
    Reranks retrieved documents using cross-encoder/ms-marco-MiniLM-L-6-v2.
    Accepts list of dicts with "content" key, returns top-K sorted by relevance.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.model_name = settings.RERANKER_MODEL
        self.model: CrossEncoder | None = None

    async def initialize(self):
        """Load the reranker model."""
        logger.info("Loading reranker model...", model=self.model_name)
        loop = asyncio.get_event_loop()
        self.model = await loop.run_in_executor(
            None, partial(CrossEncoder, self.model_name)
        )
        logger.info("Reranker model loaded", model=self.model_name)

    async def rerank(
        self, query: str, documents: list[dict], top_k: int = 5
    ) -> list[dict]:
        """
        Rerank documents by relevance to query using cross-encoder.
        Input: list of dicts with at least a "content" key.
        Output: top-K dicts sorted by relevance, with "rerank_score" added.
        """
        if not documents or not self.model:
            return documents[:top_k]

        pairs = [(query, doc["content"]) for doc in documents]

        loop = asyncio.get_event_loop()
        scores = await loop.run_in_executor(
            None, partial(self.model.predict, pairs)
        )

        for doc, score in zip(documents, scores):
            doc["rerank_score"] = float(score)

        ranked = sorted(documents, key=lambda d: d["rerank_score"], reverse=True)
        return ranked[:top_k]
