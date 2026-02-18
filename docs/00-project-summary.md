# Project Summary: AI SQL Agent for Madar

## Overview

This project builds an **AI Database Assistant** (AI SQL Agent) as a Python FastAPI microservice that integrates with the **Madar** NestJS logistics platform.

## The Two Projects

### Madar (`d:\madar`)
- **Type**: Production NestJS backend application
- **Domain**: Logistics & shipment management (B2B + B2C)
- **Stack**: NestJS 9.2.1 + TypeORM 0.3.11 + PostgreSQL + Redis + RabbitMQ
- **Scale**: 89 modules, 140+ database entities, 80+ repositories
- **Current AI**: Basic OpenAI chatbot with 7 hardcoded function-calling tools (shipment status, price, details, counts, list)
- **Auth**: JWT + Redis token storage + SECRET_KEY_AUTH service bypass
- **Infrastructure**: Docker + Azure + pm2

### Logibot_v2 (`d:\chatBot\logibot_v2`)
- **Type**: Python FastAPI microservice (AI SQL Agent)
- **Purpose**: Upgrade Madar's basic chatbot into an intelligent AI agent that can understand the full database, generate safe SQL, and answer arbitrary data questions
- **Stack**: FastAPI + LangGraph + LlamaIndex + pgvector + OpenAI + Redis

## The Goal

Replace Madar's limited function-calling chatbot (7 hardcoded functions) with an intelligent agent that:

1. **Understands the full database schema** dynamically (140+ tables)
2. **Generates safe SQL** from natural language questions in Arabic/English
3. **Uses RAG** (Retrieval-Augmented Generation) for schema + business rules
4. **Maintains conversation memory** (short-term in Redis, long-term in pgvector)
5. **Validates SQL safety** (read-only, no destructive operations)
6. **Self-corrects** via retry loops when SQL fails
7. **Learns** from repeated questions

## Architecture Flow

```
User (Chat UI)
      |
      v
NestJS (Madar) -- JWT Auth + User Context
      |
      v (HTTP POST with SERVICE_SECRET_KEY)
FastAPI (AI Service)
      |
      +-- Agent Orchestrator (LangGraph State Machine)
      |     |
      |     +-- Retrieve Schema (RAG: pgvector + BM25)
      |     +-- Retrieve Business Rules
      |     +-- Generate SQL (OpenAI o4-mini)
      |     +-- Validate SQL (sqlglot)
      |     +-- Execute Query (read-only PostgreSQL)
      |     +-- Format Response (LLM)
      |
      +-- Memory Layer
      |     +-- Short-term: Redis (last 10 messages)
      |     +-- Long-term: PostgreSQL + pgvector
      |     +-- Context Injection + Auto-summarization
      |
      v
PostgreSQL (same database as Madar, read-only access)
```

## Tech Stack

| Layer | Technology | Source |
|-------|------------|--------|
| LLM | OpenAI o4-mini | OpenAI API / Azure OpenAI |
| Embedding Model | BAAI/bge-large-en-v1.5 | Hugging Face (sentence-transformers) |
| Reranker | cross-encoder/ms-marco-MiniLM-L-6-v2 | Hugging Face (cross-encoder) |
| Vector DB | pgvector | PostgreSQL extension |
| Agent Framework | LangGraph | LangChain ecosystem |
| RAG Framework | LlamaIndex | LlamaIndex |
| SQL Parsing | sqlglot | Python library |
| API Layer | FastAPI + Uvicorn | Python |
| Cache/Memory | Redis | Same Redis as Madar (different DB) |
| Main DB | PostgreSQL | Same instance as Madar |

## Implementation Phases

### Phase 1: FastAPI Skeleton (Current)
- Project structure + all modules
- Schema extraction from PostgreSQL information_schema
- SQL generation (OpenAI) + validation (sqlglot) + execution (read-only)
- LangGraph state machine with retry loop
- Redis short-term memory
- RAG as placeholder (returns full schema)
- NestJS integration endpoint

### Phase 2: RAG System
- pgvector setup + embedding pipeline (BAAI/bge-large-en-v1.5)
- Semantic chunking (per entity, per business rule, per SQL example)
- Hybrid retrieval (cosine similarity + BM25 text search)
- Cross-encoder reranking
- Few-shot SQL examples

### Phase 3: Memory & Learning
- Long-term memory (PostgreSQL + pgvector)
- Auto-summarization every 10 messages
- Frequent query caching
- User preference learning

### Phase 4: Security & Production
- Role-based query filtering
- Column masking
- Row-level security
- Rate limiting
- EXPLAIN ANALYZE + query cost limits
- Prometheus monitoring
- Docker Compose deployment

## Key Design Decisions

1. **Separate Python service** (not inside NestJS) - LangGraph, LlamaIndex, sentence-transformers are Python-native
2. **Same PostgreSQL instance** - no data duplication, separate schema for AI tables
3. **Read-only DB access** - `default_transaction_read_only = on` + statement_timeout
4. **Schema from information_schema** (not TypeORM parsing) - more reliable, gets actual DB state
5. **Inter-service auth via SECRET_KEY_AUTH** - already exists in Madar's middleware
6. **Separate Redis DB** (db=2) - avoids collision with Madar's token storage (db=0)
