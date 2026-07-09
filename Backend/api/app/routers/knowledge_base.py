"""Knowledge Base (Phase 3.3, document/Phases/phase-3.3-knowledge-base.md):
tenant document collections -> parsed/chunked text -> Postgres full-text
search. See that doc's status note for why retrieval is FTS (tsvector/
ts_rank), not pgvector/neural embeddings as originally planned.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import auth as auth_lib
from ..fts import or_tsquery
from ..kb_parsers import EXTENSION_PARSERS, chunk_text
from ..models import KbChunk, KbCollection, KbDocument
from ..sarvam_llm import SarvamLLM
from ..schemas import (
    KbAskIn,
    KbAskOut,
    KbCollectionIn,
    KbCollectionOut,
    KbDocumentOut,
    KbSearchIn,
    KbSearchOut,
    KbSearchResultOut,
)
from ..settings import settings

router = APIRouter(prefix="/kb", tags=["knowledge-base"])

_MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB, matches the phase-3.3 doc's plan


@router.get("/collections", response_model=list[KbCollectionOut])
async def list_collections(
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[KbCollectionOut]:
    result = await db.execute(
        select(KbCollection, func.count(KbDocument.id))
        .outerjoin(KbDocument, KbDocument.collection_id == KbCollection.id)
        .where(KbCollection.tenant_id == uuid.UUID(user.tenant_id))
        .group_by(KbCollection.id)
        .order_by(KbCollection.created_at)
    )
    return [
        KbCollectionOut.model_validate(c, from_attributes=True).model_copy(
            update={"document_count": int(count)}
        )
        for c, count in result.all()
    ]


@router.post("/collections", response_model=KbCollectionOut, status_code=201)
async def create_collection(
    body: KbCollectionIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> KbCollectionOut:
    collection = KbCollection(tenant_id=uuid.UUID(user.tenant_id), name=body.name, is_default=body.is_default)
    db.add(collection)
    await db.flush()
    await db.refresh(collection)
    return KbCollectionOut.model_validate(collection, from_attributes=True)


@router.delete("/collections/{collection_id}", status_code=204)
async def delete_collection(
    collection_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    collection = await _get_collection_or_404(db, collection_id, user)
    doc_ids = (
        await db.execute(select(KbDocument.id).where(KbDocument.collection_id == collection_id))
    ).scalars().all()
    if doc_ids:
        await db.execute(KbChunk.__table__.delete().where(KbChunk.document_id.in_(doc_ids)))
        await db.execute(KbDocument.__table__.delete().where(KbDocument.id.in_(doc_ids)))
    await db.delete(collection)
    await db.flush()


@router.get("/documents", response_model=list[KbDocumentOut])
async def list_documents(
    collection_id: uuid.UUID | None = None,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> list[KbDocument]:
    conditions = [KbDocument.tenant_id == uuid.UUID(user.tenant_id)]
    if collection_id is not None:
        conditions.append(KbDocument.collection_id == collection_id)
    result = await db.execute(select(KbDocument).where(*conditions).order_by(desc(KbDocument.created_at)))
    return list(result.scalars().all())


@router.post("/documents", response_model=KbDocumentOut, status_code=201)
async def upload_document(
    collection_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> KbDocument:
    await _get_collection_or_404(db, collection_id, user)

    ext = Path(file.filename or "").suffix.lower()
    if ext not in EXTENSION_PARSERS:
        allowed = ", ".join(sorted(EXTENSION_PARSERS))
        raise HTTPException(status_code=422, detail=f"unsupported file type '{ext}' — allowed: {allowed}")

    data = await file.read()
    if len(data) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file too large (max 20 MB)")

    doc = KbDocument(
        tenant_id=uuid.UUID(user.tenant_id),
        collection_id=collection_id,
        title=file.filename or "untitled",
        mime=ext,
        size_bytes=len(data),
        status="processing",
    )
    db.add(doc)
    await db.flush()

    # Processed inline, not via a background worker (see status note) —
    # realistic document sizes parse well under a second, so a separate
    # worker process/queue isn't worth the infra this phase.
    try:
        text = EXTENSION_PARSERS[ext](data)
        chunks = chunk_text(text)
        if not chunks:
            doc.status = "failed"
            doc.error = "No extractable text found in this file"
        else:
            for i, chunk in enumerate(chunks):
                db.add(KbChunk(tenant_id=uuid.UUID(user.tenant_id), document_id=doc.id, seq=i, text=chunk))
            doc.chunk_count = len(chunks)
            doc.status = "ready"
    except Exception as exc:  # noqa: BLE001 — any parser failure surfaces as a failed doc, not a 500
        doc.status = "failed"
        doc.error = str(exc)[:500]

    await db.flush()
    await db.refresh(doc)
    return doc


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: uuid.UUID,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("admin")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> None:
    result = await db.execute(
        select(KbDocument).where(
            KbDocument.id == document_id, KbDocument.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    doc = result.scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    await db.execute(KbChunk.__table__.delete().where(KbChunk.document_id == document_id))
    await db.delete(doc)
    await db.flush()


async def _search_kb_chunks(
    db: AsyncSession, tenant_id: uuid.UUID, *, query: str, collection_ids: list[uuid.UUID] | None, top_k: int
) -> list[KbSearchResultOut]:
    """The one FTS query both `POST /kb/search` (tenant-JWT, portal) and
    `POST /internal/kb-search` (service-token, Phase 7's live Knowledge
    node — document/Phases/phase-7-live-workflow-execution-and-actions.md
    §3) run — extracted so there's exactly one search implementation, not
    a second one drifting out of sync for the agent's own caller."""
    tsquery = or_tsquery(query)
    rank = func.ts_rank(KbChunk.tsv, tsquery).label("rank")
    stmt = (
        select(KbChunk, KbDocument.title, rank)
        .join(KbDocument, KbDocument.id == KbChunk.document_id)
        .where(KbChunk.tenant_id == tenant_id)
        .where(KbDocument.status == "ready")
        .where(KbChunk.tsv.op("@@")(tsquery))
    )
    if collection_ids:
        stmt = stmt.where(KbDocument.collection_id.in_(collection_ids))
    stmt = stmt.order_by(desc(rank)).limit(max(1, min(top_k, 20)))

    rows = (await db.execute(stmt)).all()
    return [
        KbSearchResultOut(
            chunk_id=chunk.id, document_id=chunk.document_id, document_title=title, text=chunk.text, rank=float(r)
        )
        for chunk, title, r in rows
    ]


@router.post("/search", response_model=KbSearchOut)
async def search_kb(
    body: KbSearchIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> KbSearchOut:
    results = await _search_kb_chunks(
        db, uuid.UUID(user.tenant_id), query=body.query, collection_ids=body.collection_ids, top_k=body.top_k
    )
    return KbSearchOut(results=results)


@router.post("/ask", response_model=KbAskOut)
async def ask_kb(
    body: KbAskIn,
    user: auth_lib.TokenClaims = Depends(auth_lib.require_role("viewer")),
    db: AsyncSession = Depends(auth_lib.get_db),
) -> KbAskOut:
    """The portal's "Ask your knowledge" test panel — tenants verify their
    documents answer correctly before a caller does. Retrieval always runs;
    the composed answer additionally needs `sarvam_api_key` configured (same
    gating pattern as the Flow Studio simulator)."""
    search_result = await search_kb(
        KbSearchIn(query=body.query, collection_ids=body.collection_ids, top_k=5), user, db
    )
    if not settings.sarvam_api_key:
        return KbAskOut(answer=None, answer_available=False, sources=search_result.results)
    if not search_result.results:
        return KbAskOut(
            answer="I couldn't find anything about that in the knowledge base.",
            answer_available=True,
            sources=[],
        )

    context = "\n\n".join(f"[{i + 1}] {r.text}" for i, r in enumerate(search_result.results))
    system = (
        "Answer the caller's question using ONLY the numbered context snippets below — "
        "if the answer isn't in them, say you don't know rather than guessing. Cite the "
        f"snippet number(s) you used, like [1] or [1][2].\n\nContext:\n{context}"
    )
    answer = await SarvamLLM().complete(system=system, messages=[{"role": "user", "content": body.query}])
    return KbAskOut(answer=answer, answer_available=True, sources=search_result.results)


async def _get_collection_or_404(
    db: AsyncSession, collection_id: uuid.UUID, user: auth_lib.TokenClaims
) -> KbCollection:
    result = await db.execute(
        select(KbCollection).where(
            KbCollection.id == collection_id, KbCollection.tenant_id == uuid.UUID(user.tenant_id)
        )
    )
    collection = result.scalar_one_or_none()
    if collection is None:
        raise HTTPException(status_code=404, detail="collection not found")
    return collection
