# AI SQL Agent - Full Architecture & Implementation Plan

## 1. High-Level Architecture

```
User (Chat UI)
        |
        v
NestJS Application (Madar - port 3000)
        |
        v
Python AI Service (FastAPI - port 8100)
        |
        +-- Agent Orchestrator (LangGraph)
        +-- Memory Layer
        +-- RAG System
        |       +-- Embeddings (BAAI/bge-large-en-v1.5)
        |       +-- Vector DB (pgvector)
        |       +-- Hybrid Retrieval (Cosine + BM25)
        |       +-- Reranker (cross-encoder/ms-marco-MiniLM-L-6-v2)
        |
        +-- SQL Generator (OpenAI o4-mini)
        +-- SQL Validator (sqlglot)
        +-- Query Executor (read-only PostgreSQL)
        |
        v
PostgreSQL (madar_schema)
```

---

## 2. Tech Stack

| Layer | Technology | Why |
|-------|-----------|-----|
| **LLM** | OpenAI o4-mini | Fast, accurate, cost-effective |
| **Embedding Model** | BAAI/bge-large-en-v1.5 | High accuracy, excellent semantic search, performant. From Hugging Face via sentence-transformers |
| **Reranker** | cross-encoder/ms-marco-MiniLM-L-6-v2 | Cross-encoder for precise reranking after initial retrieval |
| **Vector DB** | pgvector (PostgreSQL extension) | No separate Vector DB needed, direct JOIN with metadata, easier deployment |
| **Agent Framework** | LangGraph (LangChain ecosystem) | State machine for agent orchestration, supports conditional edges and retry loops |
| **RAG Framework** | LlamaIndex | Purpose-built for RAG, excellent chunking and retrieval |
| **SQL Parsing** | sqlglot | SQL validation, AST parsing, dialect support |
| **API Layer** | FastAPI + Uvicorn | Async Python, auto-docs, fast |
| **Cache** | Redis | Session memory, frequent query caching |
| **Main DB** | PostgreSQL | Same instance as Madar |

### Python Dependencies

```
# Core
fastapi==0.115.0
uvicorn[standard]==0.30.0
pydantic==2.9.0
pydantic-settings==2.5.0
python-dotenv==1.0.1

# LLM & Agent
openai==1.50.0
langgraph==0.2.0
langchain-openai==0.2.0
langchain-core==0.3.0

# RAG & Embeddings (Hugging Face)
llama-index==0.11.0
llama-index-embeddings-huggingface==0.3.0
sentence-transformers==3.1.0

# Database
asyncpg==0.29.0
sqlalchemy[asyncio]==2.0.35
pgvector==0.3.0

# SQL Validation
sqlglot==25.0.0

# Redis
redis[hiredis]==5.1.0

# Reranking (Hugging Face)
transformers==4.45.0
torch==2.4.0

# HTTP Client
httpx==0.27.0

# Logging
structlog==24.4.0
```

---

## 3. Database Knowledge Representation

### 3.1 Schema Extraction Strategy

**Approach**: Extract directly from PostgreSQL `information_schema` (not TypeORM decorators)

**Why**: More reliable than parsing TypeScript decorators. Gets actual DB state including migrations.

**What to extract**:
- entity/table name
- columns (name, type, nullable, default, constraints)
- primary keys
- foreign keys (column, referenced table, referenced column)
- unique constraints
- indexes

### 3.2 Structured JSON Format

```json
{
  "table": "shipments",
  "columns": [
    { "name": "id", "type": "uuid", "pk": true, "nullable": false },
    { "name": "customer_id", "type": "uuid", "nullable": true, "fk": "customers.id" },
    { "name": "status", "type": "character varying", "nullable": true },
    { "name": "deleted_at", "type": "timestamp", "nullable": true },
    { "name": "created_at", "type": "timestamp", "nullable": false }
  ],
  "foreign_keys": [
    { "column": "customer_id", "references_table": "customers", "references_column": "id" }
  ]
}
```

---

## 4. RAG Design (Phase 2)

### 4.1 What to Store in RAG

#### Schema Chunks
- **One chunk per entity/table** (semantic chunking)
- Contains: table name, all columns, types, relations, foreign keys

#### Business Rules
- Soft delete enabled (WHERE deleted_at IS NULL)
- Status transitions (e.g., shipment status flow)
- User roles and permissions
- One active subscription per user
- Order status transitions

#### SQL Examples (Few-shot)
- Critical for improving SQL generation accuracy
- Common queries with correct syntax
- Examples of JOIN patterns, aggregations, date filtering

### 4.2 Chunking Strategy

**DO NOT use**: fixed-size chunking
**USE**: Semantic chunking

- Chunk per Entity
- Chunk per Business Rule section
- Chunk per SQL Example
- Overlap: 15-20%

### 4.3 Embedding Model

**Model**: `BAAI/bge-large-en-v1.5` (Hugging Face)

**Installation**: `pip install sentence-transformers`

**Usage**:
```python
from sentence_transformers import SentenceTransformer

model = SentenceTransformer('BAAI/bge-large-en-v1.5')
embeddings = model.encode(["table: shipments, columns: id, status, ..."])
```

**Why this model**:
- High accuracy on retrieval benchmarks
- Excellent semantic search capabilities
- Good performance (not too large)
- 1024-dimensional embeddings

### 4.4 Vector Storage: pgvector

**Why pgvector** (not Pinecone, Weaviate, etc.):
- Already using PostgreSQL
- No separate Vector DB needed
- Direct JOIN with metadata tables
- Easier deployment and ops
- Sufficient for this scale

**Scale-up path**: If system grows significantly, migrate to Qdrant

**SQL Setup**:
```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE ai_schema.embeddings (
    id SERIAL PRIMARY KEY,
    content TEXT NOT NULL,
    chunk_type VARCHAR(50) NOT NULL,  -- 'schema', 'rule', 'example'
    metadata JSONB,
    embedding vector(1024),  -- BAAI/bge-large-en-v1.5 dimension
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX ON ai_schema.embeddings USING ivfflat (embedding vector_cosine_ops);
```

### 4.5 Retrieval Strategy: Hybrid Retrieval

```
User Question
    |
    v
+-- Embed query (BAAI/bge-large-en-v1.5)
|
+-- Cosine Similarity Search (pgvector)
|       |
|       v
|   Top-K semantic results
|
+-- BM25 Text Search (PostgreSQL full-text)
|       |
|       v
|   Top-K keyword results
|
+-- Merge Results (reciprocal rank fusion)
|
+-- Rerank (cross-encoder/ms-marco-MiniLM-L-6-v2)
|
v
Final Top-K chunks for prompt context
```

### 4.6 Reranker Model

**Model**: `cross-encoder/ms-marco-MiniLM-L-6-v2` (Hugging Face)

**Usage**:
```python
from sentence_transformers import CrossEncoder

reranker = CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')
scores = reranker.predict([(query, doc) for doc in documents])
```

**Why**: Cross-encoders are more accurate than bi-encoders for reranking because they see both query and document together.

---

## 5. Memory System (3 Levels)

### 5.1 Short-Term Memory (Session)
- **Storage**: Redis (separate DB, db=2)
- **Size**: Last 5-10 messages per session
- **TTL**: 1 hour (configurable)
- **Key pattern**: `ai:session:{session_id}`
- **Injected into**: Every prompt as conversation history

### 5.2 Long-Term Memory
- **Storage**: PostgreSQL table + pgvector embeddings
- **Content**: Frequent questions, common queries, user preferences
- **Retrieval**: Semantic search on past successful Q&A pairs
- **Purpose**: Learn from repeated patterns

### 5.3 Conversational Context Injection

Every prompt includes:
```
Conversation History:
[last 5 messages summary]

User Question:
[current question]
```

**Important**: Store summarized history, NOT raw chat.
Auto-summarize every 10 messages using LLM.

---

## 6. Agent Architecture (LangGraph)

### State Machine Flow

```
START
  |
  v
Retrieve Schema (RAG)
  |
  v
Retrieve Business Rules (RAG)
  |
  v
Generate SQL (LLM: o4-mini)
  |
  v
Validate SQL (sqlglot)
  |--- invalid --> Regenerate (max 3 retries)
  |--- valid
  v
Execute Query (read-only PostgreSQL)
  |--- error --> Feed error to LLM, Regenerate
  |--- success
  v
Format Response (LLM)
  |
  v
END
```

### Agent State Definition

```python
class AgentState(TypedDict):
    # Input
    question: str
    session_id: str
    user_id: int
    user_type: Optional[str]
    language: str
    history: list

    # RAG
    retrieved_schema: str
    retrieved_rules: str
    retrieved_examples: str

    # SQL
    generated_sql: str
    validation_result: dict  # {"valid": bool, "errors": list}
    retry_count: int

    # Execution
    query_result: Optional[list]
    query_error: Optional[str]

    # Output
    reply: str
    sql: Optional[str]
    data: Optional[list]
```

### Conditional Edges

1. **After validation**: valid -> execute, invalid + retries < 3 -> regenerate, else -> error
2. **After execution**: success -> format, error + retries < 3 -> regenerate with error context, else -> error

---

## 7. Prompt Engineering

### SQL Generation Prompt

```
You are a PostgreSQL expert working with NestJS + TypeORM.

Database Schema:
{retrieved_schema}

Business Rules:
{retrieved_rules}

Conversation Summary:
{memory_summary}

User Question:
{question}

Generate:
1. Safe PostgreSQL SQL query
2. Short explanation
3. Mention assumptions if any
```

### Key Rules in Prompt
- Only SELECT queries
- Always `WHERE deleted_at IS NULL` for soft-deleted tables
- Use proper JOIN syntax (never implicit)
- Qualify column names with table aliases
- Default LIMIT 100

---

## 8. SQL Safety Layer (sqlglot)

### Validation Rules
- **Single statement only** (no `;` separated commands)
- **SELECT only** (no INSERT, UPDATE, DELETE, DROP)
- **Blocked keywords**: TRUNCATE, ALTER, GRANT, REVOKE, EXECUTE
- **No subquery mutations** (check AST for forbidden node types)

### Execution Safety
- `default_transaction_read_only = on` (PostgreSQL connection setting)
- `statement_timeout = 30000` (30 seconds max)
- Auto-add `LIMIT 500` if not present
- Separate read-only connection pool (max 5 connections)

---

## 9. Error Handling & Retry Loop

When SQL fails (syntax error, column not found, relation not found):

```
The previous SQL failed with:
[error message]

Regenerate the corrected query.
```

- Max 3 retry attempts
- Error context injected into regeneration prompt
- Different error handling for validation vs execution errors

---

## 10. Business Rule Enforcement

### Injection Points
1. **RAG**: Business rules stored as embeddings, retrieved contextually
2. **Prompt**: Rules injected into system prompt
3. **Validation layer**: Critical rules enforced in code

### Examples
- **Soft delete**: Force `WHERE deleted_at IS NULL`
- **Status transitions**: Validate allowed status changes
- **Active subscription**: Only one per user
- **Max rows**: Limit query results

---

## 11. Advanced Features (Phase 3+)

### Caching
- Redis cache for frequent SQL results
- Cache invalidation on data changes

### Query Explain Mode
- Run `EXPLAIN ANALYZE` before execution
- Estimate query cost
- Block expensive queries

### Query Cost Limit
- Prevent heavy queries from executing
- Configurable cost threshold

### Auto Schema Refresh
- When entities change (migrations)
- Regenerate embeddings automatically
- Webhook from NestJS migration pipeline

### Query Logging
- Log: question, generated SQL, execution time, result size
- Analytics for improving the system

---

## 12. Security Model

### Role-Based Filtering
- Different data access per user type (admin, customer, fleet, driver)
- Filter queries based on user permissions

### Column Masking
- Hide sensitive columns (passwords, tokens, personal data)
- Apply masking in query results

### Row-Level Security
- Users can only see their own data
- Customers see only their shipments
- Fleets see only assigned shipments

### Rate Limiting
- Max requests per minute per user
- Prevent abuse

### Max Rows Limit
- Default: 500 rows
- Configurable per user type

---

## 13. Production Deployment

### Docker Compose
```yaml
services:
  ai-service:
    build: ./ai_service
    ports:
      - "8100:8100"
    env_file: .env
    depends_on:
      - redis

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
```

### Infrastructure
- Dockerize FastAPI
- PostgreSQL + pgvector extension
- Redis container
- Nginx reverse proxy
- Monitoring: Prometheus + Grafana

---

## 14. NestJS Integration (Madar Side)

### New Constant
**File**: `src/common/constants.ts`
```typescript
public static AI_SERVICE_URL = process.env.AI_SERVICE_URL || 'http://localhost:8100';
```

### New Service Method
**File**: `src/module/open-ai/openai.service.ts`
```typescript
public async chatWithAIAgent(openAIDTO, lang, currentUser) {
    const response = await axios.post(`${Constants.AI_SERVICE_URL}/chat`, {
        message: openAIDTO.message,
        session_id: `user-${currentUser.id}-${Date.now()}`,
        user_id: currentUser.id,
        user_type: currentUser.userType,
        language: lang,
    }, {
        headers: { Authorization: `Bearer ${Constants.SECRET_KEY_AUTH}` },
        timeout: 60000,
    });
    return { reply: response.data.reply, sql: response.data.sql };
}
```

### New Controller Endpoint
**File**: `src/module/open-ai/openai.controller.ts`
```typescript
@Post('ai-agent')
@UseGuards(AuthGuard())
aiAgentChat(@Body() dto, @GetLanguage() lang, @GetUser() user) {
    return this.openAIService.chatWithAIAgent(dto, lang, user);
}
```

### Inter-Service Auth
- FastAPI validates `Bearer {SERVICE_SECRET_KEY}` on every request
- Must match Madar's `SECRET_KEY_AUTH` (in `auth.middleware.ts` line 36)
- NestJS handles user auth (JWT) and passes user context to FastAPI

---

## 15. Expected Performance

With correct architecture:
- **SQL accuracy**: 85-95%
- **Retrieval precision**: High (with hybrid retrieval + reranking)
- **Low hallucination** (schema-grounded generation)
- **Safe execution** (read-only, validated)

---

## 16. Top 5 Success Factors

1. **Few-shot SQL examples** - Most impactful for accuracy
2. **Strong validation layer** - Prevents dangerous queries
3. **Memory summarization** - Maintains conversation context
4. **Hybrid retrieval** - Better than semantic-only search
5. **Retry loop** - Self-correction on failures

---

## 17. Graph DB Decision

**Do we need Neo4j/ArangoDB?**

**NO** - Schema + Structured JSON is sufficient.
Graph DB would add complexity without significant benefit for this use case.

---

## 18. Folder Structure

```
ai_service/
|
+-- main.py              # FastAPI entry point
+-- config.py            # Configuration (Pydantic Settings)
+-- requirements.txt     # Python dependencies
+-- Dockerfile           # Container build
+-- .env.example         # Environment template
|
+-- agent/
|     +-- __init__.py
|     +-- graph.py       # LangGraph state machine
|     +-- state.py       # Agent state definition
|
+-- rag/
|     +-- __init__.py
|     +-- embedder.py    # BAAI/bge-large-en-v1.5 embeddings
|     +-- retriever.py   # Hybrid retrieval (cosine + BM25)
|     +-- reranker.py    # cross-encoder reranking
|
+-- memory/
|     +-- __init__.py
|     +-- short_term.py  # Redis session memory
|     +-- long_term.py   # PostgreSQL + pgvector
|
+-- sql/
|     +-- __init__.py
|     +-- generator.py   # OpenAI SQL generation
|     +-- validator.py   # sqlglot safety validation
|     +-- executor.py    # Read-only query execution
|
+-- schema/
|     +-- __init__.py
|     +-- extractor.py   # PostgreSQL schema introspection
|
+-- prompts/
|     +-- sql_prompt.txt # Prompt templates
|
+-- utils/
      +-- __init__.py
      +-- logger.py      # Structured logging
```
