from contextlib import asynccontextmanager
from typing import Optional
import time

from fastapi import FastAPI, Depends, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import structlog

from config import get_settings, Settings
from utils.logger import setup_logging
from agent.graph import AgentGraph
from schema.extractor import SchemaExtractor
from memory.short_term import ShortTermMemory
from rag.embedder import Embedder
from rag.reranker import Reranker
from rag.vector_store import VectorStore
from rag.chunker import Chunker
from rag.retriever import BUSINESS_RULES, SQL_EXAMPLES

logger = structlog.get_logger()


# --- Request/Response Models ---


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str = Field(..., min_length=1)
    user_id: int
    user_type: Optional[str] = None
    language: str = "en"


class ChatResponse(BaseModel):
    reply: str
    sql: Optional[str] = None
    data: Optional[list] = None
    session_id: str


class SchemaRefreshResponse(BaseModel):
    status: str
    entities_count: int


class HealthResponse(BaseModel):
    status: str
    version: str = "0.1.0"


class MemoryResponse(BaseModel):
    session_id: str
    messages: list


# --- Auth dependency ---


async def verify_service_token(
    authorization: str = Header(...),
    settings: Settings = Depends(get_settings),
):
    """
    Validates the inter-service Bearer token.
    Must match Madar's SECRET_KEY_AUTH for service-to-service auth.
    """
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid authorization header")
    token = authorization.split(" ", 1)[1]
    if token != settings.SERVICE_SECRET_KEY:
        raise HTTPException(status_code=401, detail="Invalid service token")
    return token


# --- Lifespan ---


async def _populate_embeddings(
    embedder: Embedder,
    vector_store: VectorStore,
    schema_extractor: SchemaExtractor,
    chunk_types: list[str] | None = None,
):
    """Generate chunks, embed them, and store in pgvector."""
    types_to_populate = chunk_types or ["schema", "rule", "example"]
    all_chunks = []

    if "schema" in types_to_populate:
        schema_chunks = Chunker.chunk_schema(schema_extractor.get_schema_chunks())
        all_chunks.extend(schema_chunks)
        logger.info("Schema chunks created", count=len(schema_chunks))

    if "rule" in types_to_populate:
        rule_chunks = Chunker.chunk_business_rules(BUSINESS_RULES)
        all_chunks.extend(rule_chunks)
        logger.info("Rule chunks created", count=len(rule_chunks))

    if "example" in types_to_populate:
        example_chunks = Chunker.chunk_sql_examples(SQL_EXAMPLES)
        all_chunks.extend(example_chunks)
        logger.info("Example chunks created", count=len(example_chunks))

    if not all_chunks:
        logger.warning("No chunks to populate")
        return 0

    # Embed all chunks in batch
    texts = [c["content"] for c in all_chunks]
    logger.info("Embedding chunks...", total=len(texts))
    embeddings = await embedder.embed_batch(texts)

    # Attach embeddings to chunks
    for chunk, emb in zip(all_chunks, embeddings):
        chunk["embedding"] = emb

    # Delete old chunks of the types being refreshed, then insert new
    for ctype in types_to_populate:
        await vector_store.delete_by_type(ctype)

    await vector_store.upsert_chunks(all_chunks)
    logger.info("Embeddings populated", total=len(all_chunks))
    return len(all_chunks)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.DEBUG)

    logger.info(
        "=== AI SQL Agent Starting ===",
        env=settings.APP_ENV,
        port=settings.APP_PORT,
        debug=settings.DEBUG,
    )

    # Validate configuration
    logger.info(
        "Configuration loaded",
        openai_configured=bool(settings.OPENAI_API_KEY) or settings.USE_AZURE,
        use_azure=settings.USE_AZURE,
        postgres_configured=bool(settings.DB_HOST),
        redis_configured=bool(settings.REDIS_URL),
        service_auth_configured=bool(settings.SERVICE_SECRET_KEY),
    )

    # 1. Initialize schema extractor
    schema_extractor = SchemaExtractor(settings)
    schema_initialized = False
    try:
        await schema_extractor.initialize()
        schema_initialized = True
        logger.info("✓ Schema extractor initialized successfully")
    except Exception as e:
        logger.error("✗ Failed to initialize schema extractor", error=str(e), exc_info=True)
        logger.warning("Service will start without schema - use /schema/refresh to retry")

    # 2. Initialize embedding model (loads HF model - slow first time)
    embedder = Embedder(settings)
    rag_initialized = False
    try:
        await embedder.initialize()
        logger.info("✓ Embedder initialized")
    except Exception as e:
        logger.error("✗ Failed to initialize embedder", error=str(e), exc_info=True)
        logger.warning("Service will start without RAG embeddings")

    # 3. Initialize vector store (creates pgvector tables if needed)
    vector_store = VectorStore(settings)
    try:
        await vector_store.initialize()
        logger.info("✓ Vector store initialized")
    except Exception as e:
        logger.error("✗ Failed to initialize vector store", error=str(e), exc_info=True)
        logger.warning("Service will start without vector store")

    # 4. Initialize reranker (loads HF cross-encoder)
    reranker = Reranker(settings)
    try:
        await reranker.initialize()
        logger.info("✓ Reranker initialized")
    except Exception as e:
        logger.error("✗ Failed to initialize reranker", error=str(e), exc_info=True)
        logger.warning("Service will start without reranker")

    # 5. Auto-populate embeddings if table is empty
    if schema_initialized and embedder.model:
        try:
            chunk_count = await vector_store.get_chunk_count()
            if chunk_count == 0:
                logger.info("No embeddings found, running initial population...")
                total = await _populate_embeddings(embedder, vector_store, schema_extractor)
                rag_initialized = True
                logger.info("✓ Initial embedding population complete", chunks=total)
            else:
                rag_initialized = True
                logger.info("✓ Embeddings already populated", chunks=chunk_count)
        except Exception as e:
            logger.error("✗ Failed to populate embeddings", error=str(e), exc_info=True)

    # 6. Initialize agent graph with RAG dependencies
    logger.info("Initializing agent graph...")
    agent_graph = AgentGraph(
        settings, schema_extractor, embedder, vector_store, reranker
    )
    logger.info("✓ Agent graph initialized")

    # 7. Initialize short-term memory (Redis)
    memory_connected = False
    short_term_memory = ShortTermMemory(settings)
    try:
        await short_term_memory.connect()
        memory_connected = True
        logger.info("✓ Short-term memory (Redis) connected")
    except Exception as e:
        logger.error("✗ Failed to connect to Redis", error=str(e), exc_info=True)
        logger.warning("Service will start without memory")

    # Store on app.state
    app.state.schema_extractor = schema_extractor
    app.state.agent_graph = agent_graph
    app.state.short_term_memory = short_term_memory
    app.state.embedder = embedder
    app.state.vector_store = vector_store

    # Final startup summary
    logger.info(
        "=== AI SQL Agent Ready ===",
        schema_initialized=schema_initialized,
        rag_initialized=rag_initialized,
        memory_connected=memory_connected,
        service_url=f"http://0.0.0.0:{settings.APP_PORT}",
        docs_url=f"http://localhost:{settings.APP_PORT}/docs",
    )

    yield

    # Cleanup
    logger.info("Shutting down AI SQL Agent...")
    try:
        await short_term_memory.disconnect()
        logger.info("✓ Redis disconnected")
    except Exception as e:
        logger.error("Failed to disconnect Redis", error=str(e))

    try:
        await schema_extractor.close()
        logger.info("✓ Schema extractor closed")
    except Exception as e:
        logger.error("Failed to close schema extractor", error=str(e))

    try:
        await agent_graph.close()
        logger.info("✓ Agent graph closed")
    except Exception as e:
        logger.error("Failed to close agent graph", error=str(e))

    logger.info("=== AI SQL Agent shut down ===")


# --- App ---

app = FastAPI(
    title="Madar AI SQL Agent",
    description="AI-powered database assistant for Madar logistics platform",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Request Logging Middleware ---


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all incoming HTTP requests and their duration."""
    start_time = time.time()

    # Force immediate console output (for debugging Windows buffering issues)
    print(f">>> [{request.method}] {request.url.path}", flush=True)

    # Log incoming request
    logger.info(
        "Incoming request",
        method=request.method,
        path=request.url.path,
        client_host=request.client.host if request.client else None,
    )

    # Process request
    try:
        response = await call_next(request)
        duration = time.time() - start_time

        # Force immediate console output
        print(f"<<< [{request.method}] {request.url.path} - {response.status_code} ({round(duration * 1000, 2)}ms)", flush=True)

        # Log response
        logger.info(
            "Request completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=round(duration * 1000, 2),
        )

        return response
    except Exception as e:
        duration = time.time() - start_time
        logger.error(
            "Request failed",
            method=request.method,
            path=request.url.path,
            error=str(e),
            error_type=type(e).__name__,
            duration_ms=round(duration * 1000, 2),
            exc_info=True,
        )
        raise


# --- Endpoints ---


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(status="healthy")


@app.post(
    "/chat",
    response_model=ChatResponse,
    dependencies=[Depends(verify_service_token)],
)
async def chat(request: ChatRequest):
    """
    Main chat endpoint. Receives a natural language question,
    generates SQL, executes it, and returns a formatted response.

    Called by NestJS (Madar) with SERVICE_SECRET_KEY auth.
    """
    # Log incoming request
    logger.info(
        "Chat request received",
        session_id=request.session_id,
        user_id=request.user_id,
        user_type=request.user_type,
        language=request.language,
        message_length=len(request.message),
    )

    try:
        agent: AgentGraph = app.state.agent_graph
        memory: ShortTermMemory = app.state.short_term_memory

        # Load conversation history
        try:
            history = await memory.get_history(request.session_id)
            logger.debug(f"Loaded {len(history)} messages from history", session_id=request.session_id)
        except Exception as e:
            logger.warning("Failed to load history from memory", error=str(e), session_id=request.session_id)
            history = []

        # Run the agent graph
        try:
            result = await agent.run(
                question=request.message,
                session_id=request.session_id,
                user_id=request.user_id,
                user_type=request.user_type,
                language=request.language,
                history=history,
            )
            logger.info(
                "Agent execution completed",
                session_id=request.session_id,
                has_sql=bool(result.get("sql")),
                has_data=bool(result.get("data")),
            )
        except Exception as e:
            logger.error(
                "Agent execution failed",
                error=str(e),
                error_type=type(e).__name__,
                session_id=request.session_id,
                user_id=request.user_id,
                message=request.message[:100],  # Log first 100 chars
                exc_info=True,
            )
            raise HTTPException(
                status_code=500,
                detail=f"Failed to process request: {str(e)}"
            )

        # Save to short-term memory
        try:
            await memory.add_message(request.session_id, "user", request.message)
            await memory.add_message(request.session_id, "assistant", result["reply"])
            logger.debug("Saved to memory", session_id=request.session_id)
        except Exception as e:
            logger.warning("Failed to save to memory", error=str(e), session_id=request.session_id, exc_info=True)

        logger.info("Chat request completed successfully", session_id=request.session_id)

        return ChatResponse(
            reply=result["reply"],
            sql=result.get("sql"),
            data=result.get("data"),
            session_id=request.session_id,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            "Unexpected error in chat endpoint",
            error=str(e),
            error_type=type(e).__name__,
            session_id=request.session_id,
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Internal server error: {str(e)}"
        )


@app.post(
    "/schema/refresh",
    response_model=SchemaRefreshResponse,
    dependencies=[Depends(verify_service_token)],
)
async def refresh_schema():
    """
    Re-extracts schema from PostgreSQL, updates internal cache,
    and re-embeds schema chunks in pgvector.
    Call this after Madar migrations or entity changes.
    """
    print(">>> [POST] /schema/refresh - Starting schema refresh...", flush=True)
    logger.info("Schema refresh requested")
    try:
        extractor: SchemaExtractor = app.state.schema_extractor
        print(">>> Extracting schema from database...", flush=True)
        count = await extractor.refresh()
        print(f">>> Schema refreshed successfully! Tables extracted: {count}", flush=True)
        logger.info("Schema refreshed successfully", entities_count=count)

        # Re-embed schema chunks in pgvector
        embedder: Embedder = app.state.embedder
        vector_store: VectorStore = app.state.vector_store
        if embedder.model:
            print(">>> Re-embedding schema chunks...", flush=True)
            await _populate_embeddings(
                embedder, vector_store, extractor, chunk_types=["schema"]
            )
            print(">>> Schema embeddings updated!", flush=True)
            logger.info("Schema embeddings refreshed")

        return SchemaRefreshResponse(status="refreshed", entities_count=count)
    except Exception as e:
        print(f">>> ERROR: Failed to refresh schema: {str(e)}", flush=True)
        logger.error(
            "Failed to refresh schema",
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Failed to refresh schema: {str(e)}"
        )


@app.get(
    "/memory/{session_id}",
    response_model=MemoryResponse,
    dependencies=[Depends(verify_service_token)],
)
async def get_memory(session_id: str):
    """Get conversation history for a session."""
    logger.info("Memory retrieval requested", session_id=session_id)
    memory: ShortTermMemory = app.state.short_term_memory
    try:
        messages = await memory.get_history(session_id)
        logger.info("Memory retrieved successfully", session_id=session_id, message_count=len(messages))
    except Exception as e:
        logger.error(
            "Failed to retrieve memory",
            error=str(e),
            error_type=type(e).__name__,
            session_id=session_id,
            exc_info=True,
        )
        messages = []
    return MemoryResponse(session_id=session_id, messages=messages)


@app.delete(
    "/memory/{session_id}",
    dependencies=[Depends(verify_service_token)],
)
async def clear_memory(session_id: str):
    """Clear conversation history for a session."""
    logger.info("Memory clear requested", session_id=session_id)
    try:
        memory: ShortTermMemory = app.state.short_term_memory
        await memory.clear(session_id)
        logger.info("Memory cleared successfully", session_id=session_id)
        return {"status": "cleared", "session_id": session_id}
    except Exception as e:
        logger.error(
            "Failed to clear memory",
            error=str(e),
            error_type=type(e).__name__,
            session_id=session_id,
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Failed to clear memory: {str(e)}"
        )


if __name__ == "__main__":
    import uvicorn
    import sys

    settings = get_settings()

    # Force unbuffered output
    sys.stdout.reconfigure(line_buffering=True)
    sys.stderr.reconfigure(line_buffering=True)

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.APP_PORT,
        reload=settings.DEBUG,
        log_level="info",
    )
