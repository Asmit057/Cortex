"""
WHAT: Chunk repository for chunk table operations.
WHY: Isolates chunk DB access from service logic. Enables batch operations
     and efficient retrieval by document or vector store IDs.
WHEN: Used by IngestionService (bulk create) and RetrievalService (lookup by IDs).
WHERE: backend/app/repositories/chunk_repo.py
HOW: Extends BaseRepository with chunk-specific batch and lookup operations.
ALTERNATIVES CONSIDERED: N/A — repository pattern.
TRADEOFFS: Batch insert uses add_all which is less efficient than COPY but simpler.
"""

from typing import Optional, Sequence
from uuid import UUID

from sqlalchemy import Row, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domain.models import Chunk
from app.repositories.base import BaseRepository


class ChunkRepository(BaseRepository[Chunk]):
    """
    WHAT: Repository for Chunk CRUD and batch operations.
    WHY: Chunks are the primary retrieval unit — efficient access is critical.
    """

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Chunk)

    async def get_by_document_id(self, document_id: UUID) -> Sequence[Chunk]:
        """
        WHAT: Fetch all chunks for a specific document.
        WHY: Used for document detail view and re-indexing.
        """
        stmt = (
            select(Chunk)
            .where(Chunk.document_id == document_id)
            .order_by(Chunk.chunk_index)
        )
        result = await self._session.execute(stmt)
        return result.scalars().all()

    async def get_by_vector_store_ids(
        self, vector_store_ids: list[int]
    ) -> Sequence[Chunk]:
        """
        WHAT: Fetch chunks by their FAISS vector store IDs.
        WHY: After FAISS search returns IDs, we need the actual chunk content.
        """
        if not vector_store_ids:
            return []
        stmt = (
            select(Chunk)
            .options(selectinload(Chunk.document))
            .where(Chunk.vector_store_id.in_(vector_store_ids))
        )
        result = await self._session.execute(stmt)
        return result.scalars().all()

    async def get_by_ids(self, chunk_ids: list[UUID]) -> Sequence[Chunk]:
        """
        WHAT: Fetch chunks by their UUIDs.
        WHY: Used for query replay and citation rendering.
        """
        if not chunk_ids:
            return []
        stmt = (
            select(Chunk)
            .options(selectinload(Chunk.document))
            .where(Chunk.id.in_(chunk_ids))
        )
        result = await self._session.execute(stmt)
        return result.scalars().all()

    async def bulk_create(self, chunks: list[Chunk]) -> list[Chunk]:
        """
        WHAT: Insert multiple chunks in a single transaction.
        WHY: Document ingestion produces many chunks — batch insert is significantly faster.
        """
        self._session.add_all(chunks)
        await self._session.flush()
        return chunks

    async def delete_by_document_id(self, document_id: UUID) -> int:
        """
        WHAT: Delete all chunks for a document.
        WHY: Used during document re-ingestion or deletion.
        """
        stmt = select(Chunk).where(Chunk.document_id == document_id)
        result = await self._session.execute(stmt)
        chunks = result.scalars().all()
        count = len(chunks)
        for chunk in chunks:
            await self._session.delete(chunk)
        await self._session.flush()
        return count

    async def get_index_signature(self) -> tuple[int, int]:
        """
        WHAT: (number of indexed chunks, highest vector id).
        WHY: Cheap check of whether an in-memory index matches the database.
        """
        stmt = select(
            func.count(Chunk.vector_store_id),
            func.coalesce(func.max(Chunk.vector_store_id), -1),
        )
        count, max_id = (await self._session.execute(stmt)).one()
        return count, max_id

    async def get_index_rows(self) -> Sequence[Row]:
        """
        WHAT: Vector id, text and embedding of every chunk.
        WHY: Everything needed to rebuild the FAISS and BM25 indexes.
        """
        stmt = (
            select(Chunk.vector_store_id, Chunk.content, Chunk.embedding)
            .where(Chunk.vector_store_id.is_not(None))
            .order_by(Chunk.vector_store_id)
        )
        return (await self._session.execute(stmt)).all()
