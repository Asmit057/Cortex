"""
WHAT: Keeps the in-memory FAISS and BM25 indexes in step with PostgreSQL.
WHY: The database is the source of truth. Containers may lose their disk or run as
     several instances (e.g. on Vercel), so each one rebuilds its indexes as needed.
WHEN: At startup, after an ingestion, and before every retrieval.
HOW: Compares (chunk count, highest vector id) of both indexes with the database and
     rebuilds from the stored embeddings when they differ.
TRADEOFFS: A rebuild reads every chunk. Fine for tens of thousands of chunks; beyond
     that, use a shared vector database such as pgvector.
"""

import asyncio

import numpy as np
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.bm25_store import BM25StoreManager
from app.infrastructure.vector_store import VectorStoreManager
from app.repositories.chunk_repo import ChunkRepository

logger = structlog.get_logger(__name__)


class IndexSyncService:
    def __init__(
        self, vector_store: VectorStoreManager, bm25_store: BM25StoreManager
    ) -> None:
        self._vector_store = vector_store
        self._bm25_store = bm25_store
        self._lock = asyncio.Lock()

    def _is_current(self, signature: tuple[int, int]) -> bool:
        return self._vector_store.signature == self._bm25_store.signature == signature

    async def sync(self, session: AsyncSession) -> bool:
        """Rebuild the indexes if they are out of date. Returns True if rebuilt."""
        repo = ChunkRepository(session)
        if self._is_current(await repo.get_index_signature()):
            return False

        async with self._lock:
            # Another request may have rebuilt them while this one waited
            if self._is_current(await repo.get_index_signature()):
                return False

            rows = await repo.get_index_rows()
            ids = [row.vector_store_id for row in rows]
            vectors = np.array(
                [np.frombuffer(row.embedding, dtype=np.float32) for row in rows],
                dtype=np.float32,
            )
            await self._vector_store.rebuild(vectors, ids)
            await self._bm25_store.rebuild([row.content for row in rows], ids)
            await self._vector_store.persist()
            await self._bm25_store.persist()
            logger.info("indexes_synced", chunks=len(ids))
            return True
