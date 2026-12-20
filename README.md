# CortexDocs ∞ — Architecture Documentation

> **Production-grade, fully observable, multi-document AI retrieval engine**

---

**Live demo:** https://cortex-seven-theta.vercel.app · **Project explanation (PDF):** [docs/CortexDocs-Project-Explanation.pdf](docs/CortexDocs-Project-Explanation.pdf)

## Quick Start

Requires Docker with about 4 GB of memory. On the first start the backend downloads two models (about 1.2 GB).

```bash
git clone https://github.com/Asmit057/Cortex.git
cd Cortex
docker compose up --build
```

Then open http://localhost:3000. API docs are at http://localhost:8000/docs.

Without further setup a **mock LLM** answers by quoting the retrieved text. For real answers, create `backend/.env` (it is git-ignored):

```env
LLM_PROVIDER=gemini
LLM_API_KEY=your-key
LLM_MODEL_NAME=gemini-2.5-flash-lite
```

If a port is taken, set `POSTGRES_PORT`, `BACKEND_PORT` or `FRONTEND_PORT` in a root `.env`. All other settings are listed in [.env.example](.env.example).

### Run the tests

```bash
docker compose run --rm --no-deps backend python -m pytest tests -q
```

## Deployment

Both parts run in one Vercel project, described by [vercel.json](vercel.json): the Next.js frontend, and the backend as a container built from [Dockerfile.vercel](backend/Dockerfile.vercel). Requests to `/api/*` go to the backend, everything else to the frontend. Vercel services and containers are beta features.

1. Import the repository in Vercel and keep the repository root as **Root Directory**.
2. Connect a PostgreSQL database (for example Neon, under **Storage**) so that `DATABASE_URL` is set.
3. Set `APP_PASSWORD` to a long password of your own. The site stays locked until you do.
4. Optionally set `LLM_PROVIDER`, `LLM_API_KEY` and `LLM_MODEL_NAME`. Without them the mock LLM answers.
5. Redeploy after changing any of these.

Differences from the Docker Compose setup:

- Uploads are limited to 4 MB, because Vercel accepts request bodies up to 4.5 MB.
- It uses a smaller reranker (`cross-encoder/ms-marco-MiniLM-L-6-v2`) to stay within 2 GB of memory.
- The disk is temporary, so each instance rebuilds its indexes from PostgreSQL. The original PDF files are not kept.
- After a quiet period the first request is slow, because the container has to start and load the models.

### Password

When `APP_PASSWORD` is set, documents, questions and settings need a login. Everyone shares the one password and sees the same documents. A login lasts 30 days; changing the password ends all of them. Docker Compose starts without a password unless you add `APP_PASSWORD` to `backend/.env`.

---

## Table of Contents

1. [System Overview](#system-overview)
2. [High-Level Design (HLD)](#high-level-design)
3. [Infrastructure & Deployment](#infrastructure--deployment)
4. [Backend — Low-Level Design](#backend--low-level-design)
5. [Frontend — Low-Level Design](#frontend--low-level-design)
6. [Data Flow: Ingestion Pipeline](#data-flow-ingestion-pipeline)
7. [Data Flow: Query Pipeline](#data-flow-query-pipeline)
8. [Design Decisions & Tradeoffs](#design-decisions--tradeoffs)
9. [Known Limitations](#known-limitations)

---

## System Overview

CortexDocs ∞ is a **Retrieval-Augmented Generation (RAG)** engine that combines hybrid search (vector + BM25), neural reranking, confidence scoring, and contradiction detection into a fully transparent document intelligence system.

```mermaid
graph TB
    subgraph "Client Layer"
        UI["Next.js 16 Frontend<br/><i>React 19 + TypeScript</i>"]
    end

    subgraph "API Layer"
        API["FastAPI Backend<br/><i>Async Python 3.11</i>"]
    end

    subgraph "Intelligence Layer"
        IS["Ingestion Service"]
        QS["Query Service"]
    end

    subgraph "Storage Layer"
        PG["PostgreSQL 16"]
        FAISS["FAISS Vector Index"]
        BM25["BM25 Keyword Index"]
    end

    subgraph "External"
        LLM["LLM Provider<br/><i>Gemini / OpenAI / Mock</i>"]
        EMBED["Embedding Model<br/><i>Sentence Transformers</i>"]
    end

    UI -->|"HTTP / SSE"| API
    API --> IS
    API --> QS
    IS --> PG
    IS --> FAISS
    IS --> BM25
    IS --> EMBED
    QS --> PG
    QS --> FAISS
    QS --> BM25
    QS --> LLM
    QS --> EMBED
```

---

## High-Level Design

### Core Architecture Principles

| Principle              | Implementation                                                                                     |
| ---------------------- | -------------------------------------------------------------------------------------------------- |
| **Full Observability** | Every pipeline stage is timed. Query logs store all intermediate results for replay and debugging. |
| **Hybrid Retrieval**   | Combines dense vector search (FAISS) with sparse keyword search (BM25) for superior recall.        |
| **Clean Architecture** | Domain models → Repositories → Services → API routes. Each layer has a single responsibility.      |
| **Async-First**        | SQLAlchemy 2.0 async sessions, async FAISS operations, non-blocking I/O throughout.                |
| **Feature Flags**      | Features (reranking, hybrid search, ...) toggled by `FF_*` environment variables on restart.                       |

### Project Structure

```
cortexdocsx/
├── docker-compose.yml          # 3-service orchestration
├── .env.example                # Environment configuration
│
├── backend/                    # Python FastAPI application
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py             # App factory + lifespan management
│   │   ├── api/v1/             # REST endpoints
│   │   ├── core/               # Config, constants, dependencies, features
│   │   ├── domain/             # SQLAlchemy ORM models
│   │   ├── infrastructure/     # External system adapters
│   │   ├── middleware/         # Cross-cutting concerns
│   │   ├── observability/      # Logging + timing
│   │   ├── repositories/      # Data access layer
│   │   ├── schemas/            # Pydantic request/response models
│   │   └── services/           # Business logic orchestrators
│   ├── tests/                  # pytest test suite
│   └── evaluation/             # RAG quality evaluation scripts
│
└── frontend/                   # Next.js 16 application
    ├── src/
    │   ├── app/                # Pages + layout
    │   ├── components/         # Navbar, Footer
    │   └── lib/                # API client + TypeScript types
    └── package.json
```

---

## Infrastructure & Deployment

### Docker Compose Stack

```mermaid
graph LR
    subgraph "Docker Network"
        FE["Frontend<br/>:3000<br/><i>Next.js</i>"]
        BE["Backend<br/>:8000<br/><i>FastAPI + Uvicorn</i>"]
        DB["PostgreSQL<br/>:5432<br/><i>Postgres 16 Alpine</i>"]
    end

    FE -->|"HTTP API calls"| BE
    BE -->|"asyncpg"| DB
    BE -->|"Local disk"| VOL["Persistent Volume<br/>FAISS + BM25 + Uploads"]
```

| Service    | Image                | Port | Purpose                                                        |
| ---------- | -------------------- | ---- | -------------------------------------------------------------- |
| `postgres` | `postgres:16-alpine` | 5432 | Relational persistence for documents, chunks, jobs, query logs |
| `backend`  | Custom Dockerfile    | 8000 | FastAPI with Uvicorn ASGI server                               |
| `frontend` | Custom Dockerfile    | 3000 | Next.js SSR/CSR application                                    |

### Persistent Volumes

- **`cortexdocs_pgdata`** — PostgreSQL data directory
- **`cortexdocs_data`** — FAISS indices, BM25 indices, uploaded PDFs

---

## Backend — Low-Level Design

### Layer Architecture

```mermaid
graph TD
    A["API Routes<br/><code>/api/v1/*</code>"] --> B["Services<br/><i>Business Logic</i>"]
    B --> C["Repositories<br/><i>Data Access</i>"]
    B --> D["Infrastructure<br/><i>External Adapters</i>"]
    C --> E["Domain Models<br/><i>SQLAlchemy ORM</i>"]
    E --> F["PostgreSQL"]
    D --> G["FAISS Vector Store"]
    D --> H["BM25 Keyword Store"]
    D --> I["LLM Provider"]

    style A fill:#2997ff,color:#fff
    style B fill:#8b5cf6,color:#fff
    style C fill:#30d158,color:#fff
    style D fill:#ff9f0a,color:#fff
    style E fill:#ff453a,color:#fff
```

---

### API Layer — `app/api/v1/`

| File                                                                                    | Endpoints                                                         | Purpose                                           |
| --------------------------------------------------------------------------------------- | ----------------------------------------------------------------- | ------------------------------------------------- |
| [health.py](backend/app/api/v1/health.py)       | `GET /health`, `GET /config`                             | Subsystem status, and tuning defaults for the UI |
| [auth.py](backend/app/api/v1/auth.py) | `POST /auth/login`, `POST /auth/logout`, `GET /auth/session` | Shared-password login with a signed cookie |
| [documents.py](backend/app/api/v1/documents.py) | `POST /documents/upload`, `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/ingestion` | PDF upload, document listing, detail fetch        |
| [query.py](backend/app/api/v1/query.py)         | `POST /query`, `POST /query/stream`, `GET /query/{id}/replay`     | Synchronous query, SSE streaming, query replay    |
| [router.py](backend/app/api/v1/router.py)       | —                                                                 | Aggregates all route prefixes under `/api/v1`     |

---

### Domain Models — `app/domain/models.py`

```mermaid
erDiagram
    Document ||--o{ Chunk : "has many"
    Document ||--o{ IngestionJob : "has many"
    QueryLog }o--|| Document : "references"

    Document {
        uuid id PK
        string original_filename
        string file_hash
        int page_count
        int chunk_count
        timestamp created_at
    }

    Chunk {
        uuid id PK
        uuid document_id FK
        int page_number
        string content
        int vector_store_id
        int token_count
        timestamp created_at
    }

    IngestionJob {
        uuid id PK
        uuid document_id FK
        string status
        int page_count
        int chunk_count
        json timing_data
        json error_details
        timestamp started_at
        timestamp completed_at
    }

    QueryLog {
        uuid id PK
        string query_text
        string intent
        float confidence_score
        json retrieval_metrics
        json timing_data
        json citations
        json contradictions
        string request_id
        timestamp created_at
    }

    IndexVersion {
        uuid id PK
        string index_type
        int version
        bool is_active
        json metadata
        timestamp created_at
    }
```

---

### Services Layer — `app/services/`

The **heart** of the application. Each service has a single responsibility:

| Service               | File                                                                                                        | Responsibility                                                                   |
| --------------------- | ----------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| **IngestionService**  | [ingestion_service.py](backend/app/services/ingestion_service.py)   | Full upload pipeline: validate → parse PDF → chunk → embed → index → persist     |
| **QueryService**      | [query_service.py](backend/app/services/query_service.py)           | Full query pipeline: intent → retrieve → rerank → compress → generate → score    |
| **ChunkingService**   | [chunking_service.py](backend/app/services/chunking_service.py)     | Semantic-aware text chunking with overlap and page tracking                      |
| **EmbeddingService**  | [embedding_service.py](backend/app/services/embedding_service.py)   | Sentence-transformer embedding generation for chunks and queries                 |
| **RetrievalService**  | [retrieval_service.py](backend/app/services/retrieval_service.py)   | Hybrid retrieval (vector + BM25) with alpha-weighted score fusion                |
| **RerankingService**  | [reranking_service.py](backend/app/services/reranking_service.py)   | Cross-encoder neural reranking of retrieved chunks                               |
| **ConfidenceService** | [confidence_service.py](backend/app/services/confidence_service.py) | Multi-factor confidence scoring (similarity + reranker + agreement + dispersion) |
| **IntentService**     | [intent_service.py](backend/app/services/intent_service.py)         | Query intent classification (precise, summary, analytical)    |

---

### Infrastructure Layer — `app/infrastructure/`

| Component        | File                                                                                                  | Technology               | Purpose                                               |
| ---------------- | ----------------------------------------------------------------------------------------------------- | ------------------------ | ----------------------------------------------------- |
| **Database**     | [database.py](backend/app/infrastructure/database.py)         | SQLAlchemy 2.0 + asyncpg | Async PostgreSQL connection pool with session factory |
| **Vector Store** | [vector_store.py](backend/app/infrastructure/vector_store.py) | FAISS                    | Dense vector index for semantic similarity search     |
| **BM25 Store**   | [bm25_store.py](backend/app/infrastructure/bm25_store.py)     | rank-bm25                | Sparse keyword index for lexical matching             |
| **LLM Provider** | [llm_provider.py](backend/app/infrastructure/llm_provider.py) | Gemini / OpenAI / Mock   | Abstraction over LLM providers with streaming support |

---

### Repository Layer — `app/repositories/`

Implements the **Repository Pattern** for clean data access:

| Repository               | Manages        | Key Operations                                    |
| ------------------------ | -------------- | ------------------------------------------------- |
| `DocumentRepository`     | `Document`     | Create, find by hash, list with pagination        |
| `ChunkRepository`        | `Chunk`        | Bulk create, find by vector IDs, find by document |
| `IngestionRepository`    | `IngestionJob` | Create, update status, track timing               |
| `QueryLogRepository`     | `QueryLog`     | Create, find by ID for replay                     |
| `IndexVersionRepository` | `IndexVersion` | Version tracking, rollback support                |

All repositories extend a `BaseRepository` with shared session management and error handling.

---

### Middleware & Observability

```mermaid
graph LR
    REQ["Incoming Request"] --> RID["RequestID Middleware<br/><i>X-Request-ID header</i>"]
    RID --> RL["Rate Limiter<br/><i>In-memory sliding window</i>"]
    RL --> EH["Error Handler<br/><i>Structured error responses</i>"]
    EH --> ROUTE["Route Handler"]
    ROUTE --> LOG["Structured Logging<br/><i>structlog + JSON</i>"]
    ROUTE --> TIMER["Pipeline Timer<br/><i>Per-stage timing</i>"]
```

| Middleware              | Purpose                                                               |
| ----------------------- | --------------------------------------------------------------------- |
| **RequestIDMiddleware** | Generates/propagates `X-Request-ID` for distributed tracing           |
| **RateLimitMiddleware** | Sliding-window rate limiting per client IP                  |
| **ErrorHandler**        | Catches exceptions, returns structured `ApiResponse` with error codes |

---

## Frontend — Low-Level Design

### Architecture

```mermaid
graph TD
    subgraph "Next.js 16 App"
        LAYOUT["layout.tsx<br/><i>Root layout + Navbar + Footer</i>"]
        PAGE["page.tsx<br/><i>Main dashboard SPA</i>"]
    end

    subgraph "Components"
        NAV["Navbar"]
        FOOT["Footer"]
    end

    subgraph "Lib"
        API["api.ts<br/><i>Typed HTTP client</i>"]
        TYPES["types.ts<br/><i>Shared TypeScript interfaces</i>"]
    end

    LAYOUT --> NAV
    LAYOUT --> PAGE
    LAYOUT --> FOOT
    PAGE --> API
    API --> TYPES
    API -->|"fetch + SSE"| BACKEND["Backend API"]
```

### Key Files

| File | Purpose |
| --- | --- |
| [page.tsx](frontend/src/app/page.tsx) | Dashboard page; owns the query stream shared by the query and telemetry panels |
| [useQueryStream.ts](frontend/src/features/query/hooks/useQueryStream.ts) | Runs a query and assembles the answer from SSE events |
| [tuningStore.ts](frontend/src/features/query/state/tuningStore.ts) | Alpha/beta/hybrid/reranking values chosen in the UI (Zustand) |
| [useDashboard.ts](frontend/src/features/dashboard/hooks/useDashboard.ts) | Document list, upload and config (TanStack Query) |
| [TransparencyPanel.tsx](frontend/src/features/transparency/components/TransparencyPanel.tsx) | Confidence, retrieval metrics, latency and contradictions |
| [api.ts](frontend/src/core/config/api.ts) | Backend base URL from `NEXT_PUBLIC_API_URL` |

### Frontend Technologies

| Technology          | Purpose                                                          |
| ------------------- | ---------------------------------------------------------------- |
| **Next.js 16**      | React framework with Turbopack, SSR/CSR hybrid                   |
| **React 19**        | UI rendering with hooks and concurrent features                  |
| **TypeScript**      | Full type safety across all components                           |
| **Framer Motion**   | Smooth page transitions, component animations, layout animations |
| **Lucide React**    | Consistent icon system                                           |
| **Tailwind CSS v4** | Utility-first styling with custom theme extension                |

---

## Data Flow: Ingestion Pipeline

The complete journey of a PDF document from upload to indexed knowledge:

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Frontend
    participant API as FastAPI
    participant IS as IngestionService
    participant CS as ChunkingService
    participant ES as EmbeddingService
    participant DB as PostgreSQL
    participant VS as FAISS
    participant BM as BM25

    U->>FE: Drop PDF file
    FE->>API: POST /api/v1/documents/upload<br/>(multipart/form-data)

    API->>IS: ingest_document(file, filename, mime)

    Note over IS: Stage 1 — Validation
    IS->>IS: _validate_file()<br/>Size, MIME, magic bytes

    Note over IS: Stage 2 — PDF Parsing
    IS->>IS: _parse_pdf()<br/>PyMuPDF page-by-page

    Note over IS: Stage 3 — Persistence
    IS->>DB: Create Document record
    IS->>DB: Create IngestionJob record

    Note over IS: Stage 4 — Chunking
    IS->>CS: chunk_pages(pages)<br/>Semantic chunking with overlap

    Note over IS: Stage 5 — Embedding
    IS->>ES: embed_chunks(chunks)<br/>Sentence-transformer vectors

    Note over IS: Stage 6 — Chunk Persistence
    IS->>DB: Bulk insert Chunk records<br/>with embedding and vector_store_id

    Note over IS: Stage 7 — Vector Indexing
    IS->>VS: rebuild(embeddings, ids)<br/>from the database

    Note over IS: Stage 8 — BM25 Indexing
    IS->>BM: rebuild(texts, ids)<br/>from the database

    IS->>DB: Update IngestionJob status → completed
    IS-->>API: (Document, Job, Timing)
    API-->>FE: ApiResponse with pipeline timing
    FE-->>U: Show pipeline stages + metrics
```

### Pipeline Stages (Timed)

| #   | Stage                    | What Happens                                                            |
| --- | ------------------------ | ----------------------------------------------------------------------- |
| 1   | **Validation**           | File size check, MIME type verification, PDF magic bytes inspection     |
| 2   | **PDF Parsing**          | PyMuPDF extracts text page-by-page with metadata                        |
| 3   | **Document Persistence** | `Document` + `IngestionJob` records created in PostgreSQL               |
| 4   | **Chunking**             | Semantic-aware splitting with configurable overlap and max token limits |
| 5   | **Embedding**            | Sentence-transformer generates dense vectors for each chunk             |
| 6   | **Chunk Persistence**    | `Chunk` records bulk-inserted with their embedding and `vector_store_id` |
| 7   | **Vector Indexing**      | FAISS index rebuilt from the embeddings in PostgreSQL                   |
| 8   | **BM25 Indexing**        | BM25 keyword index rebuilt from the chunk texts in PostgreSQL           |

---

## Data Flow: Query Pipeline

The complete journey from user question to verified, cited answer:

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Frontend
    participant API as FastAPI
    participant QS as QueryService
    participant INT as IntentService
    participant RS as RetrievalService
    participant RR as RerankingService
    participant CS as ConfidenceService
    participant LLM as LLM Provider
    participant DB as PostgreSQL

    U->>FE: Type question + hit Search
    FE->>API: POST /api/v1/query<br/>{query, alpha, beta, ...}

    API->>QS: execute_query(query, params)

    Note over QS: Stage 1 — Intent Classification
    QS->>INT: classify(query)
    INT-->>QS: intent (precise/summary/analytical)

    Note over QS: Stage 2 — Query Embedding
    QS->>QS: embed_query(query)

    Note over QS: Stage 3 — Hybrid Retrieval
    QS->>RS: retrieve(query_vector, query_text)
    RS->>RS: Vector search (FAISS, top-k)
    RS->>RS: BM25 search (keyword, top-k)
    RS->>RS: Score fusion (α·vector + β·BM25)
    RS-->>QS: ranked candidates

    Note over QS: Stage 4 — Neural Reranking
    QS->>RR: rerank(query, candidates)
    RR-->>QS: rescored + reordered chunks

    Note over QS: Stage 5 — Context Optimization
    QS->>QS: _optimize_context_budget()<br/>Score-based token budget allocation

    Note over QS: Stage 6 — Contradiction Detection
    QS->>QS: Detect conflicting claims<br/>across source documents

    Note over QS: Stage 7 — LLM Generation
    QS->>LLM: generate(prompt + context)
    LLM-->>QS: response_text

    Note over QS: Stage 8 — Confidence Scoring
    QS->>CS: score(similarity, reranker, agreement, dispersion)
    CS-->>QS: ConfidenceBreakdown

    Note over QS: Stage 9 — Audit Logging
    QS->>DB: Create QueryLog<br/>Full telemetry record

    QS-->>API: QueryResponse
    API-->>FE: Full response with citations,<br/>confidence, timing, metrics
    FE-->>U: Render answer + transparency panels
```

### Query Pipeline Stages (Timed)

| #   | Stage                       | What Happens                                                                     |
| --- | --------------------------- | -------------------------------------------------------------------------------- |
| 1   | **Intent Classification**   | Classifies query as precise, summary or analytical           |
| 2   | **Query Embedding**         | Generates dense vector representation of the user's question                     |
| 3   | **Hybrid Retrieval**        | Parallel vector (FAISS) + keyword (BM25) search with alpha-weighted score fusion |
| 4   | **Neural Reranking**        | Cross-encoder rescores and reorders candidates for relevance                     |
| 5   | **Context Optimization**    | Greedy token-budget allocation — highest-scored chunks fill context first        |
| 6   | **Contradiction Detection** | Compares numbers that share a unit across sources                   |
| 7   | **LLM Generation**          | Context-grounded answer generation with citation instructions                    |
| 8   | **Confidence Scoring**      | Four-factor score: similarity + reranker + agreement + dispersion                |
| 9   | **Audit Logging**           | Full telemetry (timing, scores, citations, contradictions) persisted for replay  |

---

## Design Decisions & Tradeoffs

### Why Hybrid Retrieval (Vector + BM25)?

> Pure vector search struggles with exact keyword matching (product codes, version numbers). Pure BM25 misses semantic similarity. Combining them with tunable **α** gives the best of both worlds.

### Why FAISS over Pinecone/Weaviate/Qdrant?

> **Simple and self-contained.** FAISS is battle-tested (Meta), fast, and needs no extra service. Embeddings are also stored in PostgreSQL, so every instance can rebuild its index. The tradeoff is that each instance holds the whole index in memory.

### Why Repository Pattern over raw SQL?

> Clean separation of data access from business logic. Repositories return domain objects, services compose them. This makes the query service testable without a real database.

### Why Full Audit Logging (QueryLog)?

> Every query execution is **deterministically replayable**. The `QueryLog` stores all intermediate results — retrieval scores, reranking positions, confidence components. Critical for debugging production issues and evaluating RAG quality over time.

### Why Async Throughout?

> PDF parsing and embedding are I/O-bound. Async PostgreSQL (asyncpg) + async FAISS operations + non-blocking HTTP ensure the server handles concurrent uploads and queries without thread-pool exhaustion.

---

## Known Limitations

- One shared password, with no user accounts or per-user document separation.
- PDFs only, and only those with a text layer (no OCR).
- Documents cannot be deleted from the UI or the API.
- Contradiction detection compares any two numbers with the same unit, so it also flags unrelated figures.
- The answer is streamed to the browser after the LLM has finished, not token by token from the LLM.
- Every instance holds all chunks in memory and rebuilds its indexes after a change. Beyond tens of thousands of chunks, a shared vector store such as pgvector is the better choice.
- There are no database migrations. After changing a model in `models.py`, recreate the tables (`docker compose down -v` deletes all local data).
- `IndexVersion`, FAISS snapshots and the answer cache settings exist but are not used by the pipeline yet.

---

> **CortexDocs ∞** — Built for precision. Observable by design.
