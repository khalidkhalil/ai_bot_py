تمام 👌
ده **Document كامل هندسي Production-Level** لبناء:

> 🧠 AI SQL Agent فوق NestJS + TypeORM + PostgreSQL
> باستخدام RAG + Memory + Agent Flow + Validation + Hybrid Retrieval

مكتوب كأنه Technical Design Doc جاهز للتنفيذ 👇

---

# 📘 AI Database Assistant – Full Technical Architecture

---

# 1️⃣ الهدف

بناء AI Agent يقدر:

- يفهم Schema + Relations + Business Rules
- يحتفظ بالميموري وسياق المحادثة
- يولد SQL آمن
- ينفذ على PostgreSQL
- يرجع نتائج مفهومة
- يتعلم من الأسئلة المتكررة

---

# 2️⃣ High-Level Architecture

```
User (Chat UI)
        │
        ▼
NestJS Application
        │
        ▼
Python AI Service (FastAPI)
        │
        ├── Agent Orchestrator (LangGraph)
        ├── Memory Layer
        ├── RAG System
        │       ├── Embeddings
        │       ├── Vector DB
        │       ├── Hybrid Retrieval
        │       └── Reranker
        │
        ├── SQL Generator (LLM)
        ├── SQL Validator
        ├── Query Executor
        │
        ▼
PostgreSQL
```

---

# 3️⃣ Tech Stack النهائي

| Layer           | Technology                 |
| --------------- | -------------------------- |
| LLM             | o4-mini                    |
| Embedding Model | BAAI/bge-large-en-v1.5     |
| Vector DB       | pgvector (داخل PostgreSQL) |
| Agent Framework | LangGraph                  |
| RAG Framework   | LlamaIndex                 |
| SQL Parsing     | sqlglot                    |
| API Layer       | FastAPI                    |
| Cache           | Redis                      |
| Main DB         | PostgreSQL                 |

---

# 4️⃣ Database Knowledge Representation

## 4.1 استخراج Schema من TypeORM

استخدم:

```
dataSource.entityMetadatas
```

واستخرج:

- entity name
- table name
- columns
- types
- nullability
- unique
- relations
- foreign keys
- indexes

### تخزين Structured JSON

```json
{
  "entity": "Order",
  "table": "orders",
  "fields": [
    { "name": "id", "type": "uuid", "pk": true },
    { "name": "user_id", "type": "uuid", "fk": "users.id" },
    { "name": "status", "type": "enum" },
    { "name": "created_at", "type": "timestamp" }
  ],
  "relations": [{ "type": "many-to-one", "target": "User" }]
}
```

---

# 5️⃣ RAG Design

---

## 5.1 ماذا نخزن في RAG

### 1️⃣ Schema chunks

- Entity per chunk

### 2️⃣ Business rules

مثال:

- user can have only one active subscription
- soft delete is enabled
- order status transitions allowed

### 3️⃣ SQL Examples

مهم جدًا لتحسين التوليد

---

## 5.2 Chunking Strategy

❌ لا تستخدم fixed size chunking
✅ استخدم Semantic Chunking:

- Chunk لكل Entity
- Chunk لكل Business Rule Section
- Chunk لكل SQL Example

Overlap: 15–20%

---

## 5.3 Embedding Model

استخدم:

BAAI/bge-large-en-v1.5

ليه؟

- دقة عالية
- ممتاز في semantic search
- performant

---

## 5.4 Vector Storage

بما إنك PostgreSQL:

### استخدم pgvector

مميزات:

- لا تحتاج Vector DB منفصلة
- join مباشر مع metadata
- أسهل deployment
- أقل تعقيد

لو النظام كبر جدًا:
انتقل لـ Qdrant

---

## 5.5 Retrieval Strategy

### Hybrid Retrieval

1️⃣ Query → Embedding
2️⃣ Cosine similarity search
3️⃣ BM25 text search
4️⃣ Merge results
5️⃣ Rerank باستخدام cross encoder

### Reranker Model

cross-encoder/ms-marco-MiniLM-L-6-v2

---

# 6️⃣ Memory System (مهم جدًا 🔥)

لازم عندك 3 مستويات Memory:

---

## 6.1 Short-Term Memory (Session Memory)

- آخر 5–10 رسائل
- محفوظة في Redis
- تُحقن في Prompt

---

## 6.2 Long-Term Memory

- الأسئلة المتكررة
- الاستعلامات الشائعة
- user preferences

Stored في:

- PostgreSQL table
- embeddings لها في pgvector

---

## 6.3 Conversational Context Injection

في كل Prompt:

```
Conversation History:
[last 5 messages summary]

User Question:
[current question]
```

⚠️ الأفضل تخزن Summary مش raw chat
اعمل auto summarization كل 10 رسائل

---

# 7️⃣ Agent Architecture (LangGraph)

استخدم LangGraph

## State Machine:

```
START
  ↓
Retrieve Schema
  ↓
Retrieve Business Rules
  ↓
Generate SQL
  ↓
Validate SQL
   ├── invalid → Regenerate
   └── valid
         ↓
Execute
         ↓
Format Response
         ↓
END
```

---

# 8️⃣ Prompt Engineering Template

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

---

# 9️⃣ SQL Safety Layer

قبل التنفيذ:

### باستخدام sqlglot

تحقق من:

- No DROP
- No TRUNCATE
- No DELETE without WHERE
- No UPDATE without WHERE
- No multiple statements
- Only SELECT (in chat mode)

---

# 🔟 Execution Layer

الأفضل:

Python يولد SQL
NestJS ينفذه عبر TypeORM QueryRunner

أو

Python ينفذ مباشرة لو له access

---

# 1️⃣1️⃣ Error Handling Loop

لو حصل:

- syntax error
- column not found
- relation not found

ترجع الخطأ للموديل:

```
The previous SQL failed with:
[column does not exist]

Regenerate the corrected query.
```

---

# 1️⃣2️⃣ Business Rule Enforcement

Business rules تُحقن في:

- RAG
- Prompt
- Validation layer (لو critical)

مثال:
لو soft delete enabled
أجبر query تضيف:

```
WHERE deleted_at IS NULL
```

---

# 1️⃣3️⃣ تحسينات متقدمة

## ✅ Caching

Redis

- cache frequent SQL results

## ✅ Query Explain Mode

قبل التنفيذ:
EXPLAIN ANALYZE

## ✅ Query Cost Limit

منع queries الثقيلة جدًا

## ✅ Auto Schema Refresh

لما entity تتغير:

- regenerate embeddings

## ✅ Query Logging

سجل:

- السؤال
- SQL
- execution time
- result size

---

# 1️⃣4️⃣ Security Model

- Role-based filtering
- Column masking
- Row-level security
- Rate limiting
- Max rows limit

---

# 1️⃣5️⃣ Folder Structure (Python Service)

```
ai_service/
│
├── main.py
├── agent/
│     ├── graph.py
│     ├── state.py
│
├── rag/
│     ├── embedder.py
│     ├── retriever.py
│     ├── reranker.py
│
├── memory/
│     ├── short_term.py
│     ├── long_term.py
│
├── sql/
│     ├── generator.py
│     ├── validator.py
│     ├── executor.py
│
├── prompts/
│     ├── sql_prompt.txt
│
└── utils/
```

---

# 1️⃣6️⃣ هل تحتاج Graph DB؟

بديل لـ Neo4j هو ArangoDB

لكن في حالتك:

❌ مش ضروري
Schema + Structured JSON كفاية جدًا

Graph DB هتزود تعقيد بدون فائدة كبيرة

---

# 1️⃣7️⃣ الأداء المتوقع

لو معماريته صح:

- SQL accuracy: 85–95%
- Retrieval precision عالي
- Low hallucination
- Safe execution

---

# 1️⃣8️⃣ Production Deployment

- Dockerize FastAPI
- Dockerize PostgreSQL + pgvector
- Redis container
- Nginx reverse proxy
- Monitoring (Prometheus)

---

# 1️⃣9️⃣ أهم 5 عوامل نجاح

1. Few-shot SQL examples
2. Validation Layer قوية
3. Memory summarization
4. Hybrid Retrieval
5. Retry loop

---

# 🔥 النتيجة النهائية

هتكون بنيت:

- AI Database Copilot
- Context-aware
- Stateful
- Business-aware
- Safe
- Scalable

---

لو تحب
الخطوة الجاية نعمل:

- Implementation Roadmap أسبوع بأسبوع
- أو نبدأ نكتب FastAPI skeleton
- أو نكتب LangGraph flow بالكود

قولي نبدأ منين 👌
