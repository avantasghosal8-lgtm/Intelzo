# Phase 3.3 — Knowledge Base (tenant documents → agent answers)

**Owner:** Backend engineer + frontend engineer
**Duration:** 2–3 weeks
**Depends on:** Phase 3.1 (UI kit); self-hosted object storage configured
(`object_storage_*` settings — the same MinIO the recordings need; TODO.md infra item)
**Pairs with:** 3.2's Knowledge node (activates it), but also works for
`type:"prompt"` flows as a tenant-wide tool — 3.2 is not a hard dependency.

---

## 1. Objective

Give tenants a place to maintain the business content their agent should know —
price lists, menus, FAQs, policies, product sheets — as **uploaded documents (PDF,
Word, Excel/CSV, TXT/Markdown) and crawled URLs**, automatically parsed, chunked,
embedded, and retrieved by the agent mid-call (RAG). Today the only way to "train"
the agent is pasting everything into the system prompt, which breaks past a page of
content and is unmaintainable. Every competitor (Retell, Vapi, Synthflow, ElevenLabs)
ships exactly this feature; it is usually the #1 asked question from prospects
("how do I feed it our data?").

**Self-host constraint honored end-to-end:** files in MinIO-compatible storage,
vectors in the existing Postgres via **pgvector**, embeddings from a **new
self-hosted service** (`AI/services/embeddings`) — no external embedding API, no
managed vector DB.

## 2. Concepts & data model

- **Collection** — a named group of documents ("Menu & Pricing", "Policies"). Flows
  attach collections (3.2 Knowledge node `collections: []`; empty = tenant's default
  collection). Keeps retrieval scoped: the booking flow doesn't search HR policies.
- **Document** — one upload or URL source. Statuses: `processing → ready | failed`
  (with a human-readable failure reason). URL sources support manual **Re-sync**.
- **Chunk** — retrieval unit with embedding + provenance (page/sheet/row range).

```
kb_collections (id, tenant_id, name, is_default, created_at)
kb_documents   (id, tenant_id, collection_id, source_kind file|url, title,
                storage_key, source_url, mime, size_bytes, status, error,
                chunk_count, created_at, updated_at)
kb_chunks      (id, tenant_id, document_id, seq, text, meta JSONB,
                embedding vector(1024), tsv tsvector)   -- pgvector + FTS
```

RLS on all three, same policy pattern as every other tenant table. Postgres image
moves to `pgvector/pgvector:pg16` (drop-in superset of the current image) +
`CREATE EXTENSION vector` migration. HNSW index on `embedding`, GIN on `tsv`.

## 3. Ingestion pipeline

New **background worker** (first one in the stack — 3.4 and 3.5 reuse it):
**`arq`** (MIT, Redis-backed, async — fits the existing async SQLAlchemy stack far
better than Celery), run as its own container beside the API.

Upload flow: portal → `POST /kb/documents` (multipart) → API streams file to object
storage, creates row (`processing`), enqueues job → worker: parse → clean → chunk
(~400-token windows, 15% overlap; tables row-wise with header context) → embed in
batches via the embeddings service → insert chunks → `ready`.

**Parsers (thin, permissive licenses — deliberately not the kitchen-sink
`unstructured` dep):** `pypdf` (PDF), `python-docx` (Word), `openpyxl` (Excel — each
sheet's header row is prepended to row-chunks so "what does a large pizza cost" can
hit a spreadsheet row), CSV/TXT/MD native, URLs via `httpx` + `selectolax` (MIT)
with same-domain single-page fetch v1 (no recursive crawling yet).

**Embeddings service — `AI/services/embeddings`:** same FastAPI microservice pattern
as whisper/indic-tts. Model: **BGE-M3** (MIT, 1024-dim, strong multilingual incl.
Hindi/Hinglish — non-negotiable for this market; `multilingual-e5-large` is the
fallback candidate). CPU-viable for ingestion; query-time embedding of one string is
fast. `GET /healthz`, `POST /embed {texts: []}`.

**Limits (enforced, plan-gated later in Phase 5):** 20 MB/file, 200 docs/tenant,
50k chunks/tenant, allowed MIME allowlist, ingestion rate-limited per tenant.

## 4. Retrieval & agent integration

- `POST /kb/search {query, collection_ids?, top_k}` (service-token + tenant JWT
  variants): **hybrid** — pgvector cosine + Postgres FTS, fused with reciprocal-rank
  fusion; returns chunks with document title + location for citations. Budget:
  **p95 < 300 ms** including query embedding (measured this phase — it sits inside
  live-call latency).
- **Agent:** a `search_knowledge` function tool. For `type:"prompt"` flows it's
  available tenant-wide when the tenant has a ready collection (the tool description
  tells the LLM what the KB contains, generated from collection names). For
  workflows, the 3.2 Knowledge node scopes collections and prompts the LLM to answer
  *from retrieved content only*, with a per-node fallback edge ("couldn't find it")
  instead of hallucinating.
- `RuntimeConfig` gains an optional `knowledge` block (collection ids + service URL);
  `extra="forbid"` means a coordinated `packages/schemas` version bump.

## 5. Portal — `/knowledge`

New "Build" section page:

- Collections rail + document table: type icon, title, size, chunk count, status
  (with processing spinner / failure reason), uploaded-by/when, kebab (rename,
  move, re-sync, delete). Drag-and-drop multi-file upload with per-file progress.
- **"Ask your knowledge" test panel** (the trust feature): type a question, see the
  answer the agent would give plus the retrieved chunks with scores and sources.
  Tenants verify their menu answers correctly *before* a caller does.
- Document detail drawer: chunk preview with search-term highlighting.
- Flow Studio's Knowledge node panel gets a collection multi-select (closing the
  3.2 stub).

## 6. Technical tasks

1. Postgres image swap + `vector` extension migration + three tables with RLS + indexes.
2. `AI/services/embeddings` (BGE-M3) with the standard service Dockerfile/healthz.
3. `arq` worker container + job plumbing (settings: `redis_url` reused).
4. Parsers + chunker (unit-tested per format against fixture files, including a
   Hindi PDF and a multi-sheet Excel).
5. Routers: `kb_collections`, `kb_documents` (upload/list/delete/re-sync), `kb/search`;
   pytest incl. RLS cross-tenant, oversize rejection, failed-parse status.
6. Agent tool + RuntimeConfig extension + schemas version bump.
7. Portal page + test panel + Flow Studio node hookup.
8. Seed: demo tenant gets a small "Restaurant menu" collection (fixture PDF + Excel)
   so the test panel demos instantly.

## 7. Testing & validation

| Test | Pass criteria |
|---|---|
| Ingestion per format (PDF/DOCX/XLSX/CSV/MD/URL) | correct chunk counts, Excel rows carry header context, Hindi text intact |
| Hybrid retrieval quality smoke | 20-question fixture set over seeded docs: expected doc in top-3 for ≥ 18 |
| Latency | `kb/search` p95 < 300 ms warm on dev hardware |
| RLS | tenant A never retrieves tenant B chunks (direct SQL + API) |
| Failure UX | corrupt PDF → `failed` + reason in UI, no stuck `processing` |
| Simulator + KB | 3.2 text simulator answers a menu question with a citation, and takes the fallback edge for an unanswerable one |

## 8. Exit criteria

A tenant uploads their real menu/price list (PDF or Excel), asks five questions in
the test panel, gets grounded answers with sources, attaches the collection to a
flow, and the text simulator answers from it. No external service was touched.

> **Status — 2026-07-04.** Implemented and verified live, with one major scope
> deviation flagged up front: **retrieval is Postgres full-text search (tsvector +
> `ts_rank`), not pgvector + a self-hosted neural embedding model as originally
> planned.** This environment has no GPU and can't reliably download/run a
> multi-hundred-MB embedding model (BGE-M3 or otherwise), so building the
> `AI/services/embeddings` microservice + pgvector pipeline this doc specifies would
> have meant shipping something untested or nothing at all. FTS is a real,
> production-legitimate retrieval technique — it's exact/keyword-strong (the common
> case for menus, price lists, FAQs) and weaker on paraphrase-heavy semantic queries
> than true embeddings would be. Upgrading to pgvector later is additive (new column
> + index, swap the ranking query), not a rewrite — the collections/documents/chunks
> data model doesn't change.
>
> **What shipped:** `kb_collections`/`kb_documents`/`kb_chunks` tables with RLS
> (chunk text has a `GENERATED ALWAYS AS (to_tsvector(...)) STORED` column + GIN
> index); parsers for `.txt`/`.md`/`.csv`/`.pdf`/`.docx`/`.xlsx` (`pypdf`,
> `python-docx`, `openpyxl` — all thin, permissive-license, pure-Python-ish, no GPU);
> a simple word-window chunker (220 words, 40 overlap); `GET/POST /kb/collections`,
> `DELETE /kb/collections/{id}` (cascades), `GET/POST /kb/documents`,
> `DELETE /kb/documents/{id}`, `POST /kb/search`, and `POST /kb/ask` (composes a
> cited answer via the same `SarvamLLM` client Phase 3.2 built, gated 501→graceful
> "sources only" — never a hard failure — when `sarvam_api_key` is unset). 27 new
> backend tests, 144/144 total green. Portal ships a full `/knowledge` page:
> collections rail, drag-and-drop upload with live status (processing/ready/failed),
> and the "Ask your knowledge" test panel showing the composed answer (or a clear
> "needs Sarvam configured" note) plus every matching passage with its rank.
> `Backend/api/scripts/seed.py` gained a "Clinic Info" collection + document so the
> panel demos instantly.
>
> **Real bugs found and fixed during this session's own verification** (not user
> reports): (1) `Column "tsv" is a generated column` — SQLAlchemy doesn't
> automatically exclude a column from INSERT statements just because it's never
> assigned in Python; it needs the column mapped with `Computed(...)`, which also
> tells the ORM to omit it regardless of DDL origin — fixed and tests re-verified
> immediately. (2) `plainto_tsquery` ANDs every search term, so a natural multi-word
> question ("what are your opening hours") returned **zero** results the instant any
> single word wasn't in the source text — caught during the browser verification
> pass, not by a unit test. Fixed by rewriting the AND-tsquery to an OR-tsquery
> (`'&' → '|'` on its string form) so partial term overlap still ranks and surfaces
> results instead of failing silently to empty. (3) **The portal's own
> `/api/backend/[...path]` proxy forwarded every request body through `.text()`**,
> which UTF-8-decodes and silently corrupts non-UTF-8 bytes — invisible for the
> portal's JSON-only traffic through Phase 3.2, but this phase's multipart file
> uploads (PDF/DOCX/XLSX are binary) would have been mangled before ever reaching
> the backend. Fixed by switching to `arrayBuffer()`, matching the byte-faithful
> principle Phase 3.1 already established on the response side for CSV exports.
>
> **Other deviations from this doc:**
> - **Original file bytes are not persisted** — only the extracted/chunked text is
>   stored. No "download original" or "re-process with different chunking" feature
>   exists this pass; re-uploading is the only way to change a document today.
> - **No background worker (`arq` or otherwise)** — ingestion runs inline within the
>   upload request. Realistic document sizes parse in well under a second; a queue
>   is real infra this phase didn't need to justify.
> - **No URL/web-page ingestion** — file upload only. The doc's `source_kind
>   file|url` distinction and re-sync feature aren't built.
> - **The Flow Studio Knowledge node references real collections** (a working
>   multi-select against `/kb/collections`, persisted on the node), but the flow
>   **engine's execution of a Knowledge node still doesn't call `/kb/search`** — it
>   remains the Phase 3.2 stub (always takes its next-node target). Wiring the
>   engine to actually query mid-conversation is real, scoped work (deciding how a
>   found-vs-not-found answer folds into the single-exit node model) deferred to
>   keep this phase's boundary honest rather than half-wire it.
> - **`/kb/search` and `/kb/ask` aren't exposed to `AI/agent`** — same "portal +
>   backend done, live voice integration deferred" boundary as Phase 3.2's workflow
>   engine, for the same reason (no live LiveKit to test against this session).
