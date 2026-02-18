"""
Hybrid retrieval: semantic search (pgvector cosine) + BM25 text search.
Merges results with Reciprocal Rank Fusion and reranks using cross-encoder.

Retrieval Flow:
1. Embed query using BAAI/bge-large-en-v1.5
2. Cosine similarity search in pgvector
3. BM25 full-text search in PostgreSQL
4. Merge results (reciprocal rank fusion)
5. Rerank using cross-encoder/ms-marco-MiniLM-L-6-v2
6. Return top-K chunks separated by type
"""

from config import Settings
from schema.extractor import SchemaExtractor
from rag.embedder import Embedder
from rag.vector_store import VectorStore
from rag.reranker import Reranker
import structlog

logger = structlog.get_logger()


# Business rules for Madar (source data for RAG chunking and embedding)
BUSINESS_RULES = """
- Soft delete is enabled: Most tables have a deleted_at column. Always add WHERE deleted_at IS NULL.
- Shipment status transitions: pending -> assigned -> picked_up -> in_transit -> delivered | cancelled
- User types: admin, customer, fleet, driver
- Data access: Customers see only their shipments, Fleets see only assigned shipments, Admins see all.
- UUID primary keys: Most entities use UUID type for id columns.
- TypeORM naming: snake_case column names.
- Timestamps: Most entities have created_at and updated_at columns.
"""

SQL_EXAMPLES = """
-- Count shipments by status
SELECT status, COUNT(*) as count
FROM shipments
WHERE deleted_at IS NULL
GROUP BY status;

-- Shipments for a customer with details
SELECT s.id, s.shipment_number, s.status, s.price, s.created_at,
       c.name as customer_name
FROM shipments s
JOIN customers c ON s.customer_id = c.id
WHERE s.customer_id = :customer_id AND s.deleted_at IS NULL
ORDER BY s.created_at DESC
LIMIT 100;

-- Revenue by fleet
SELECT f.name as fleet_name, SUM(i.amount) as total_revenue
FROM invoices i
JOIN fleets f ON i.fleet_id = f.id
WHERE i.deleted_at IS NULL AND i.status = 'paid'
GROUP BY f.name
ORDER BY total_revenue DESC;

-- Active drivers with trucks
SELECT d.name, t.plate_number, tt.name as truck_type
FROM drivers d
JOIN driver_trucks dt ON d.id = dt.driver_id
JOIN trucks t ON dt.truck_id = t.id
LEFT JOIN truck_types tt ON t.truck_type_id = tt.id
WHERE d.deleted_at IS NULL AND d.is_active = true
LIMIT 100;

-- Shipment with full details (joins)
SELECT s.id, s.shipment_number, s.status, s.price,
       c.name as customer_name,
       f.name as fleet_name,
       d.name as driver_name
FROM shipments s
LEFT JOIN customers c ON s.customer_id = c.id
LEFT JOIN fleets f ON s.fleet_id = f.id
LEFT JOIN drivers d ON s.driver_id = d.id
WHERE s.deleted_at IS NULL
ORDER BY s.created_at DESC
LIMIT 100;
"""


class HybridRetriever:
    """
    Retrieves relevant schema chunks, business rules, and SQL examples
    using hybrid search (cosine + BM25) with cross-encoder reranking.
    """

    def __init__(
        self,
        settings: Settings,
        schema_extractor: SchemaExtractor,
        embedder: Embedder,
        vector_store: VectorStore,
        reranker: Reranker,
    ):
        self.settings = settings
        self.schema_extractor = schema_extractor
        self.embedder = embedder
        self.vector_store = vector_store
        self.reranker = reranker
        self.top_k = settings.RAG_TOP_K  # 5

    async def retrieve(self, query: str) -> dict:
        """
        Hybrid retrieval pipeline:
        1. Embed query with BGE prefix
        2. Cosine similarity search (pgvector)
        3. BM25 full-text search (PostgreSQL tsvector)
        4. Reciprocal Rank Fusion
        5. Cross-encoder reranking
        6. Separate by chunk_type, return formatted strings
        """
        logger.info("Starting hybrid retrieval", query=query[:100])

        # Step 1: Embed query with BGE retrieval prefix
        query_for_embedding = (
            f"Represent this sentence for searching relevant passages: {query}"
        )
        query_embedding = await self.embedder.embed(query_for_embedding)

        # Step 2: Cosine similarity search (over-fetch for fusion)
        fetch_k = self.top_k * 4
        chunk_types = ["schema", "rule", "example"]

        cosine_results = await self.vector_store.cosine_search(
            query_embedding, chunk_types=chunk_types, top_k=fetch_k
        )
        logger.debug("Cosine search results", count=len(cosine_results))

        # Step 3: BM25 full-text search
        bm25_results = await self.vector_store.bm25_search(
            query, chunk_types=chunk_types, top_k=fetch_k
        )
        logger.debug("BM25 search results", count=len(bm25_results))

        # Step 4: Reciprocal Rank Fusion
        fused = self._reciprocal_rank_fusion(cosine_results, bm25_results, k=60)
        logger.debug("Fused results", count=len(fused))

        # Step 5: Rerank top candidates with cross-encoder
        candidates = fused[: self.top_k * 3]
        reranked = await self.reranker.rerank(
            query, candidates, top_k=self.top_k * 2
        )
        logger.debug("Reranked results", count=len(reranked))

        # Step 6: Separate by chunk_type
        schema_chunks = [d for d in reranked if d["chunk_type"] == "schema"]
        rule_chunks = [d for d in reranked if d["chunk_type"] == "rule"]
        example_chunks = [d for d in reranked if d["chunk_type"] == "example"]

        # Fallback: if no rules or examples found in top results, include all
        # (they're small sets and always relevant as context)
        if not rule_chunks:
            rule_chunks = await self.vector_store.get_all_by_type("rule")
        if not example_chunks:
            example_chunks = await self.vector_store.get_all_by_type("example")

        result = {
            "schema": "\n\n".join(d["content"] for d in schema_chunks),
            "rules": "\n".join(f"- {d['content']}" for d in rule_chunks),
            "examples": "\n\n".join(d["content"] for d in example_chunks),
        }

        logger.info(
            "Hybrid retrieval complete",
            schema_chunks=len(schema_chunks),
            rule_chunks=len(rule_chunks),
            example_chunks=len(example_chunks),
        )
        return result

    def _reciprocal_rank_fusion(
        self,
        cosine_results: list[dict],
        bm25_results: list[dict],
        k: int = 60,
    ) -> list[dict]:
        """
        Reciprocal Rank Fusion (RRF) to merge two ranked lists.
        Formula: score(d) = sum( 1 / (k + rank_i(d)) ) for each ranker i.
        """
        doc_scores: dict[str, float] = {}
        doc_map: dict[str, dict] = {}

        for rank, doc in enumerate(cosine_results):
            key = doc["content"]
            doc_scores[key] = doc_scores.get(key, 0) + 1.0 / (k + rank + 1)
            doc_map[key] = doc

        for rank, doc in enumerate(bm25_results):
            key = doc["content"]
            doc_scores[key] = doc_scores.get(key, 0) + 1.0 / (k + rank + 1)
            if key not in doc_map:
                doc_map[key] = doc

        sorted_keys = sorted(doc_scores, key=lambda x: doc_scores[x], reverse=True)

        result = []
        for key in sorted_keys:
            doc = doc_map[key].copy()
            doc["rrf_score"] = doc_scores[key]
            result.append(doc)
        return result
