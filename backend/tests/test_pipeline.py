"""Regression tests for the ingestion, retrieval, query and API layers."""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import fitz
import httpx
import numpy as np
import pytest
import pytest_asyncio

from app.api.v1 import query as query_api
from app.core.dependencies import get_query_service
from app.domain.models import Document, IngestionJob
from app.core.config import get_settings
from app.infrastructure.bm25_store import BM25StoreManager
from app.infrastructure.database import get_session, prepare_database_url
from app.infrastructure.vector_store import VectorStoreManager
from app.main import create_app
from app.repositories.chunk_repo import ChunkRepository
from app.repositories.ingestion_repo import IngestionRepository
from app.schemas.documents import DocumentResponse
from app.services.confidence_service import ConfidenceService
from app.services.index_sync_service import IndexSyncService
from app.services.ingestion_service import IngestionService
from app.services.intent_service import IntentService
from app.services.query_service import QueryService
from app.services.reranking_service import RerankingService
from app.services.retrieval_service import RetrievalService


@pytest.fixture
def pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "The warranty period for the product is 24 months from purchase.\n"
        "Customers must register online to activate their coverage.",
    )
    return doc.tobytes()


@pytest_asyncio.fixture
async def make_index_sync(tmp_path, monkeypatch):
    """Factory for index sync services, each standing in for a separate instance."""
    count = 0

    async def make() -> IndexSyncService:
        nonlocal count
        count += 1
        monkeypatch.setattr(get_settings(), "FAISS_INDEX_DIR", str(tmp_path / f"f{count}"))
        monkeypatch.setattr(get_settings(), "BM25_INDEX_DIR", str(tmp_path / f"b{count}"))
        vector_store, bm25_store = VectorStoreManager(), BM25StoreManager()
        await vector_store.initialize()
        await bm25_store.initialize()
        return IndexSyncService(vector_store, bm25_store)

    return make


@pytest_asyncio.fixture
async def ingestion(async_session, make_index_sync, mock_embedding_service):
    mock_embedding_service.embed_texts = AsyncMock(
        side_effect=lambda texts: np.random.rand(len(texts), 384).astype(np.float32)
    )
    return IngestionService(async_session, await make_index_sync(), mock_embedding_service)


class TestIngestion:
    @pytest.mark.asyncio
    async def test_completed_document_is_reported_and_deduplicated(
        self, ingestion, pdf_bytes
    ):
        doc, job, _ = await ingestion.ingest_document(pdf_bytes, "a.pdf", "application/pdf")
        assert DocumentResponse.from_document(doc, job).status == "COMPLETED"

        again, _, _ = await ingestion.ingest_document(pdf_bytes, "a.pdf", "application/pdf")
        assert again.id == doc.id

    @pytest.mark.asyncio
    async def test_failed_document_can_be_uploaded_again(
        self, ingestion, mock_embedding_service, pdf_bytes
    ):
        working = mock_embedding_service.embed_texts
        mock_embedding_service.embed_texts = AsyncMock(side_effect=RuntimeError("boom"))
        with pytest.raises(RuntimeError):
            await ingestion.ingest_document(pdf_bytes, "a.pdf", "application/pdf")

        mock_embedding_service.embed_texts = working
        doc, job, _ = await ingestion.ingest_document(pdf_bytes, "a.pdf", "application/pdf")
        assert job.status == "completed"
        assert doc.chunk_count > 0

    def test_only_recent_unfinished_jobs_count_as_running(self):
        now = datetime.now(timezone.utc)
        recent = IngestionJob(status="embedding", started_at=now)
        abandoned = IngestionJob(status="embedding", started_at=now - timedelta(hours=1))
        assert IngestionService._is_in_progress(recent)
        assert not IngestionService._is_in_progress(abandoned)

    @pytest.mark.asyncio
    async def test_latest_job_per_document(self, async_session):
        doc = Document(
            filename="a", original_filename="a", file_size_bytes=1,
            mime_type="application/pdf", file_hash="h",
        )
        async_session.add(doc)
        await async_session.flush()
        now = datetime.now(timezone.utc)
        async_session.add_all([
            IngestionJob(document_id=doc.id, status="failed", created_at=now),
            IngestionJob(
                document_id=doc.id, status="completed", created_at=now + timedelta(seconds=5)
            ),
        ])
        await async_session.flush()
        jobs = await IngestionRepository(async_session).get_latest_by_document_ids([doc.id])
        assert jobs[doc.id].status == "completed"


class TestIndexSync:
    @pytest.mark.asyncio
    async def test_another_instance_rebuilds_its_indexes_from_the_database(
        self, ingestion, async_session, make_index_sync, pdf_bytes
    ):
        await ingestion.ingest_document(pdf_bytes, "a.pdf", "application/pdf")

        other = await make_index_sync()
        assert await other.sync(async_session) is True
        assert await other.sync(async_session) is False  # already current

        stored = (await ChunkRepository(async_session).get_index_rows())[0]
        ids, scores = await other._vector_store.search(
            np.frombuffer(stored.embedding, dtype=np.float32), top_k=1
        )
        assert ids == [stored.vector_store_id]
        assert scores[0] == pytest.approx(1.0, abs=1e-4)

    @pytest.mark.asyncio
    async def test_saved_index_is_reused_after_a_restart(
        self, ingestion, async_session, pdf_bytes
    ):
        await ingestion.ingest_document(pdf_bytes, "a.pdf", "application/pdf")
        vector_store = ingestion._index_sync._vector_store
        bm25_store = ingestion._index_sync._bm25_store
        expected = vector_store.signature

        await vector_store.initialize()
        await bm25_store.initialize()
        assert vector_store.signature == bm25_store.signature == expected


class TestDatabaseUrl:
    def test_managed_postgres_url(self):
        url, args = prepare_database_url(
            "postgresql://u:p@ep-x-pooler.aws.neon.tech/db?sslmode=require&channel_binding=require"
        )
        assert url.drivername == "postgresql+asyncpg"
        assert not url.query
        assert args["ssl"] == "require"
        assert args["statement_cache_size"] == 0

    def test_local_url_is_unchanged(self):
        raw = "postgresql+asyncpg://u:p@localhost:5432/db"
        url, args = prepare_database_url(raw)
        assert url.render_as_string(hide_password=False) == raw
        assert args == {}


class TestRetrieval:
    @pytest.mark.asyncio
    async def test_hybrid_can_be_disabled_per_request(
        self, mock_vector_store, mock_bm25_store, mock_embedding_service
    ):
        service = RetrievalService(mock_vector_store, mock_bm25_store, mock_embedding_service)
        results = await service.retrieve("q", enable_hybrid=False)
        mock_bm25_store.search.assert_not_awaited()
        assert all(r["bm25_score"] == 0 for r in results)

        await service.retrieve("q", enable_hybrid=True)
        mock_bm25_store.search.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_reranker_scores_are_used_as_returned(self):
        service = RerankingService()
        service._model = MagicMock()
        service._model.predict.return_value = np.array([0.02, 0.97])
        ranked = await service.rerank("q", [{"content": "a"}, {"content": "b"}])
        assert [c["reranker_score"] for c in ranked] == pytest.approx([0.97, 0.02])


def _query_service(retrieval, reranking, chunks):
    return QueryService(
        session=AsyncMock(),
        retrieval_service=retrieval,
        reranking_service=reranking,
        confidence_service=ConfidenceService(),
        intent_service=IntentService(),
        llm_provider=SimpleNamespace(generate=AsyncMock(return_value="answer")),
        chunk_repo=SimpleNamespace(
            get_by_vector_store_ids=AsyncMock(
                side_effect=lambda ids: [chunks[i] for i in ids]
            )
        ),
        query_log_repo=SimpleNamespace(create=AsyncMock()),
        index_sync=SimpleNamespace(sync=AsyncMock()),
    )


class TestConfidence:
    @staticmethod
    def _chunk(score, content, document="a.pdf"):
        return {
            "final_score": score, "reranker_score": score,
            "content": content, "document_name": document, "page_number": 1,
        }

    def test_one_relevant_passage_beats_none(self):
        service = ConfidenceService()
        answered = service.compute_confidence(
            [self._chunk(0.99, "a b"), self._chunk(0.01, "c d"), self._chunk(0.0, "e f")], "q"
        )
        unanswered = service.compute_confidence(
            [self._chunk(0.01, "a b"), self._chunk(0.0, "c d"), self._chunk(0.0, "e f")], "q"
        )
        assert answered.overall > 0.6
        assert unanswered.overall < 0.4

    def test_contradictions_ignore_irrelevant_passages(self):
        found = ConfidenceService().detect_contradictions([
            self._chunk(0.98, "warranty of 24 months", "manual.pdf"),
            self._chunk(0.21, "warranty of 12 months", "brochure.pdf"),
            self._chunk(0.0, "replace the filter after 6 months", "other.pdf"),
        ])
        assert [(c.value_a, c.value_b) for c in found] == [("24 months", "12 months")]


class TestAdaptiveRetrieval:
    @pytest.mark.asyncio
    async def test_better_expanded_results_reach_the_answer(self):
        chunks = {
            i: SimpleNamespace(
                id=uuid.uuid4(), document_id=uuid.uuid4(), vector_store_id=i,
                document=SimpleNamespace(original_filename="d.pdf"),
                page_number=1, content=f"text number {i}",
            )
            for i in range(3)
        }

        def hit(i):
            return {
                "vector_store_id": i, "vector_score": 0.1,
                "bm25_score": 0.0, "combined_score": 0.1,
            }

        retrieval = MagicMock()
        retrieval.retrieve = AsyncMock(side_effect=[[hit(0)], [hit(0), hit(1), hit(2)]])
        retrieval._vector_store.total_vectors = 3
        retrieval._embedding_service.model_name = "m"

        async def rerank(query, items, top_k=None):
            for item in items:
                item["reranker_score"] = 0.95 if item["content"].endswith("2") else 0.01
            return sorted(items, key=lambda c: c["reranker_score"], reverse=True)

        reranking = SimpleNamespace(rerank=rerank, model_name="r")
        response = await _query_service(retrieval, reranking, chunks).execute_query("q")

        assert retrieval.retrieve.await_count == 2
        assert response.citations[0].chunk_preview == "text number 2"


@pytest_asyncio.fixture
async def client(async_session):
    app = create_app()  # lifespan is not run: no models or PostgreSQL needed
    app.dependency_overrides[get_session] = lambda: async_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        c.app = app
        yield c


class TestApi:
    @pytest.mark.asyncio
    async def test_document_list_includes_status(self, client, async_session):
        doc = Document(
            filename="a", original_filename="a.pdf", file_size_bytes=1,
            mime_type="application/pdf", file_hash="h",
        )
        async_session.add(doc)
        await async_session.flush()
        async_session.add(
            IngestionJob(document_id=doc.id, status="failed", error_message="bad file")
        )
        await async_session.commit()

        body = (await client.get("/api/v1/documents")).json()
        listed = body["data"]["documents"][0]
        assert listed["status"] == "FAILED"
        assert listed["error_message"] == "bad file"

    @pytest.mark.asyncio
    async def test_config_has_the_fields_the_frontend_validates(self, client):
        data = (await client.get("/api/v1/config")).json()["data"]
        for name in ("alpha", "beta"):
            assert {"min", "max", "step", "default", "description"} <= set(
                data["hyperparameters"][name]
            )
        assert {"max_file_size_mb", "max_pages"} <= set(data["limits"])

    @pytest.mark.asyncio
    async def test_rate_limit_errors_are_readable_cross_origin(self, client):
        headers = {"Origin": "http://localhost:3000"}
        for _ in range(40):
            response = await client.get("/api/v1/config", headers=headers)
        assert response.status_code == 429
        assert response.headers["access-control-allow-origin"] == "http://localhost:3000"

    @pytest.mark.asyncio
    async def test_stream_keeps_line_breaks(self, client):
        text = "Findings:\n\n1. First\n2. Second\n"
        response = MagicMock(response_text=text, chunk_scores=[], citations=[], contradictions=[])
        response.intent = "precise"
        response.query_id = uuid.uuid4()
        response.timing.stages = []
        response.timing.total_ms = 1.0
        response.timing.model_dump.return_value = {}
        response.confidence.model_dump.return_value = {}
        response.retrieval_metrics.model_dump.return_value = {}
        response.model_versions = {}
        response.feature_flags = {}
        service = SimpleNamespace(execute_query=AsyncMock(return_value=response))
        client.app.dependency_overrides[get_query_service] = lambda: service

        body = (await client.post("/api/v1/query/stream", json={"query": "q"})).text
        events = [e.split("\n", 1) for e in body.strip().split("\n\n")]
        answer = "".join(
            query_api.json.loads(data.removeprefix("data: "))["text"]
            for name, data in events
            if name == "event: answer"
        )
        assert answer == text
        assert events[-1][0] == "event: done"
