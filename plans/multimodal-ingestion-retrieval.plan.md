# Multimodal ingestion and retrieval implementation plan

Status: implementation completed in the current checkout. The remote Supabase
migrations and provider-backed smoke tests remain deployment checks.

## Goal

Adapt the pipeline in `plans/langchain_multimodal_reference.py` to Ragster's
existing multi-tenant FastAPI, Supabase, and Pinecone design. Preserve its core
idea: extract text, tables, and images; index a searchable summary for each
retrieval unit; retain a durable link to the original evidence; and return the
original evidence after a summary matches.

The notebook is a prototype, not a deployable backend design. Its `InMemoryStore`
cannot survive restarts or serve multiple workers, its Chroma vector store is
not Ragster's Pinecone index, its image payloads are too large and sensitive for
vector metadata, and its base64 sniffing does not establish a safe image type.
The implementation must use the tenant and document boundaries already in this
repository.

## Repository fit and current constraints

- `src/__init__.py` is the routed FastAPI application (`src:app`). The ingestion,
  retrieval, chat, and document routers are currently not registered because
  their imports are incomplete. Re-register each only after its dependencies
  work; keep `src/main.py` out of the application path.
- `src/auth` resolves a verified Supabase user, enterprise, role, and department
  grants. The browser never supplies an authoritative tenant or Pinecone
  namespace.
- `src/vector_store/service.py` writes to one shared Pinecone Documents API
  index. It embeds the string field `chunk_text` through index-configured
  integrated embedding and stores app metadata as JSON in
  `ragster_metadata`. Azure embeddings are a separate API and are not part of
  this pipeline.
- Namespaces are `<enterprise_id>/<department_id>`. All candidate searches and
  writes must derive these from the verified principal/document row.
- `src/documents/service.py` already describes a private PDF lifecycle and
  expects `extract_document`, `chunk_document`, and Sarvam OCR functions, but
  `src/ingestion/` is empty in this checkout. The service expects an authoritative
  Supabase `documents` catalog and `tenant-pdfs` Storage bucket; the migration
  referred to in other plan/README files is absent here.
- `src/retrieval/` is empty. The existing vector service returns matched text and
  JSON metadata, but there is no summary-to-original evidence lookup or
  department-fanout retrieval service.
- The reference uses `partition_pdf(strategy="hi_res")`, Unstructured elements,
  LangChain summarization, Groq for text summaries, and a vision-capable chat
  model for image descriptions. This repo declares Unstructured and
  `langchain-groq`, but the configured Groq key/model and a vision endpoint are
  not established contracts. Provider availability, accepted image formats,
  data retention, and cost limits must be confirmed/configured before enabling
  those calls. OCR credentials must remain separate from embedding credentials.

## Target data flow

```mermaid
flowchart LR
  U[Verified admin upload] --> C[Document catalog: processing]
  U --> S[Private original PDF in Supabase Storage]
  S --> P[Page and element extraction]
  P --> E[Typed text, table, and image evidence]
  E --> M[Bounded summaries]
  E --> O[Durable evidence objects keyed by document/revision/evidence ID]
  M --> V[Pinecone chunk_text in derived tenant/department namespace]
  V --> Q[Authorized query across granted department namespaces]
  Q --> H[Resolve matches to original evidence objects]
  H --> R[Ranked typed evidence with source locations]
```

Every searchable Pinecone child record carries a stable `document_id`,
`document_revision`, `evidence_id`, `modality`, and location in
`ragster_metadata`. The Pinecone `chunk_text` contains only a bounded text chunk
or generated summary. Original text/table/image evidence is stored durably
outside Pinecone and fetched only after the candidate's tenant, department,
document, revision, and active lifecycle are checked against trusted records.

Use Supabase Storage for the original PDF and, after confirming bucket limits and
retention policy, a private sidecar object per document revision for canonical
extracted evidence. Keep sidecar paths server-generated and tenant scoped. Do not
put base64 images, extracted full text, secrets, or authorization decisions in
Pinecone metadata. If the existing database migration can safely hold an
evidence manifest, use it for object references and hashes; do not introduce
large evidence blobs into Postgres rows.

## Contracts to settle before implementation

Define versioned Pydantic contracts for:

- `ExtractedEvidence`: `evidence_id`, `document_id`, `revision`, `department_id`,
  `modality` (`text`, `table`, `image`), page/location, extracted payload or
  private object reference, extraction method, and warnings.
- `SearchableUnit`: `unit_id`, `evidence_id`, searchable summary/chunk text,
  modality, source location, and pipeline version. One evidence item may produce
  multiple text chunks; one table or image normally produces one concise summary.
- `IngestionResult`: page count, evidence counts by modality, indexed unit IDs,
  warnings, pipeline version, and terminal document status. Never return raw
  image payloads through the ingestion status API.
- `RetrievalRequest`: query, optional bounded conversation context, and `k`.
  No client-supplied tenant, namespace, role, or department list.
- `AccessScope`: built only from `CurrentPrincipal`; includes enterprise ID,
  user ID, role, and authorized department IDs.
- `EvidenceCandidate` and `RetrievalResult`: ranking score/rank, matched summary,
  resolved original evidence, source document/title/page, modality, and trace ID.

Define deterministic IDs scoped by enterprise, department, document, revision,
and evidence/unit identity. Indexing a retry of the same revision must replace
the same IDs. A new revision must not collide with the old revision.

## Implementation phases

### Phase 0 — Reconcile and freeze contracts

- Confirm the deployed Pinecone schema still accepts `chunk_text` and
  `ragster_metadata`, the 40 KB metadata cap, supported document operations, and
  namespace behavior. Do not migrate or recreate the shared index automatically.
- Reconcile the missing Supabase migration and current `DocumentService` fields:
  catalog constraints, private bucket, chunk IDs, active/deleted states,
  revisions, cleanup paths, and sidecar evidence references. The department and
  enterprise IDs must have consistency constraints.
- Decide accepted upload formats. The currently documented lifecycle is PDF-only
  while the README also describes a separate multi-format ingest endpoint. Make
  the first integrated API match the PDF document lifecycle; treat other formats
  as a later extension.
- Set explicit limits for bytes, pages, pixels, extracted text, number/size of
  elements, model input/output tokens, per-document image count, concurrency,
  and provider spend. Reuse existing caps only where the actual service enforces
  them.

**Acceptance:** contract and migration/schema discrepancies are recorded; no
tenant-selected fields or unbounded provider operation remain.

### Phase 1 — Deterministic extraction and canonical evidence

- Implement `src/ingestion/schemas.py`, `service.py`, and focused extraction
  modules. Use the declared Unstructured PDF partition path as the multimodal
  parser, with `infer_table_structure=True`, bounded high-resolution processing,
  and image extraction only when configured. Verify runtime dependencies and
  system packages for the selected strategy before selecting it as default.
- Normalize parser output by type. Preserve page numbers, element order, table
  HTML/text, image bytes, extraction warnings, and parent/child relationships.
  Do not use Python type-name string matching as the persisted modality
  contract; map known parser element classes to explicit enum values.
- Keep reliable native text when table/image extraction fails. Deduplicate
  repeated elements deterministically and reject malformed or empty PDFs with
  clear document status/error codes.
- Store a versioned JSON manifest and image binaries as private revision-scoped
  sidecar objects. Validate MIME using decoded bytes and parser output; generate
  storage paths server-side. Keep a checksum for each object.
- Provide a local/offline parser entry point for fixtures so parser behavior can
  be reviewed without credentials or provider calls.

**Acceptance:** text, table, image, mixed, blank, rotated, malformed, oversized,
and encrypted fixtures produce bounded typed evidence or explicit errors; the
original PDF remains recoverable and sidecar artifacts are private.

### Phase 2 — Summary generation adapters

- Separate deterministic extraction from provider-backed summaries behind
  injected interfaces. Text chunks and table content use a text-only summarizer;
  image evidence uses a verified vision summarizer and sends a valid MIME/data
  representation, not arbitrary base64 classified by decode success.
- Preserve table structure (headers, cells, row labels) in both the summary input
  and original evidence. Summaries must include relevant numbers and labels and
  must not be treated as authoritative evidence by themselves.
- Add provider timeout, bounded concurrency, retry policy, response validation,
  redacted errors, per-document request/token limits, and an explicit
  provider-disabled path. Never log document content or image payloads.
- The existing `llm_api_key` alias and `langchain-groq` dependency do not by
  themselves establish a usable provider/model. Add exact settings and model IDs
  only after endpoint capabilities and account entitlements are confirmed. Keep
  image summarization disabled when no verified vision adapter is configured;
  retain image evidence and expose a warning rather than silently dropping it.

**Acceptance:** mocked adapters cover success, empty/malformed response, timeout,
rate limit, and partial failure; provider calls are bounded and disabled by
default until configured.

### Phase 3 — Search unit creation and tenant-safe indexing

- Convert canonical evidence into searchable units. Split long text by semantic
  structure/section and token-safe size; preserve table rows/headers and page
  anchors. Use summaries as additional searchable text linked to their source
  evidence. Do not replace source text with summaries.
- Extend `VectorStoreService` only as needed for deterministic evidence/unit IDs
  and safe metadata. Retain the current `chunk_text` plus JSON
  `ragster_metadata` document schema and Pinecone integrated embedding. Avoid a
  second embedding call through Azure.
- Derive namespace from the authoritative document row, never request data.
  Store all unit IDs on the catalog row or revision manifest so retries,
  replacement, soft delete, restore, and cleanup can act on exact IDs.
- Bound Pinecone batches and verify every upsert count. On partial failures,
  remove newly written IDs where possible and leave the document non-searchable
  with an actionable status; record cleanup failure for idempotent retry.

**Acceptance:** repeat indexing is idempotent; document revisions are isolated;
metadata limits are enforced; failed/processing/deleted documents cannot be
returned as active evidence.

### Phase 4 — Document lifecycle integration and API

- Complete `src/ingestion/routes.py` and connect the ingestion service to the
  existing `DocumentService` lifecycle. Admin-only uploads and mutations remain
  enforced server-side; members may read/search only granted departments.
- Keep the existing route contract if compatible (`POST /api/v1/documents/
  upload` and its catalog operations). If retaining a standalone
  `/documents/ingest` endpoint, define whether it creates a catalog-backed PDF
  or is removed; do not have it write untracked chunks.
- Create catalog and storage state before expensive extraction; transition
  through processing to ready/needs-review only after all evidence references
  and Pinecone units are committed. Errors leave failed/retryable state and do
  not expose partial results.
- Make replace, delete, restore, and retry revision-aware. Remove old unit IDs
  only after the new revision is safely indexed and catalog pointers are updated.
  For soft delete, remove or make ineligible all searchable units and ensure
  retries are idempotent.
- Restore router registration in `src/__init__.py` only after the full route
  dependency chain imports and the required migration is present.

**Acceptance:** upload/list/download/replace/delete/restore/retry use one
authoritative document lifecycle; members cannot mutate; cross-enterprise and
ungranted department requests are rejected without revealing document
existence.

### Phase 5 — Authorized semantic retrieval and evidence resolution

- Implement `src/retrieval/schemas.py`, `service.py`, `dependencies.py`, and
  `routes.py`. Construct `AccessScope` from `CurrentPrincipal`; reject empty
  department scope. Search each authorized `<enterprise>/<department>` namespace
  with bounded concurrency and `k`, then merge deterministically by score/rank.
- Search the original query against summary and source-text units in the existing
  Pinecone integrated-embedding index. No lexical/hybrid strategy is assumed by
  the notebook and none is required for this implementation.
- Treat Pinecone metadata as an untrusted lookup hint, not an ACL. Before
  returning a candidate, verify its document/revision/evidence reference against
  the authoritative catalog/manifest, confirm active lifecycle and that the
  namespace department remains in the principal scope, then resolve original
  evidence from private storage. Drop missing, stale, malformed, or unauthorized
  references and report a partial/degraded retrieval state without leaking them.
- Return typed text/table/image evidence. For images, return a safe reference and
  optional small preview only if product policy permits; do not place raw base64
  in the prompt or API response by default. Preserve document title, page,
  modality, rank, chunk ID and trace ID for citations.
- Apply bounded result count, maximum evidence bytes/tokens, and deterministic
  de-duplication by `(department_id, document_id, revision, evidence_id)`. Do not
  include arbitrary conversation context in retrieval authorization.
- Reconnect `/api/v1/retrieval` and chat only when typed evidence serialization
  works. If chat remains text-only, convert authorized table/image evidence to
  safe textual descriptions; do not claim the answer model can consume images
  until its vision support is verified.

**Acceptance:** every returned candidate is from an authorized department and
active catalog revision; matched summaries resolve to original evidence; missing
and stale references fail closed; source location/modality survive API
serialization.

### Phase 6 — Verification and rollout

- Add offline unit/API tests for extraction normalization, ID stability,
  partial provider/Pinecone failure, document lifecycle transitions, authorized
  department fan-out, stale evidence rejection, and two-enterprise isolation.
- Use synthetic fixtures for pipeline tests. Keep provider tests mocked by
  default; any live provider smoke test is separately opt-in and uses approved
  synthetic content and bounded spend.
- Compare representative documents against the reference pipeline: text-only,
  tables, figures/charts, and mixed pages. Review extracted evidence and summary
  faithfulness before enabling image summarization broadly.
- Record pipeline version in document/revision manifests so re-indexing after
  parser or summarizer changes is explicit and reversible.
- Restore app router imports in stages: ingestion/document lifecycle, retrieval,
  then chat. Check app startup and OpenAPI registration at each stage.

**Release criteria:** zero unauthorized evidence in negative tests; no provider
calls without configuration; no ready catalog record without complete searchable
units; no orphaned active units after replacement/deletion; source citations map
back to the original document and page.

## Explicit non-goals for the first implementation

- Replacing Pinecone with Chroma or keeping parent documents in process memory.
- Sending all page images to an LLM or storing base64 in Pinecone/Postgres.
- Trusting generated summaries as source-of-truth policy text.
- Adding BM25, RRF, query expansion, reranking, answer sufficiency grading, or
  corrective retrieval. These can be measured and planned after this adapted
  baseline works.
- Adding a new durable queue before the existing synchronous lifecycle is
  restored and its limits are measured. If uploads require background jobs,
  design a persistent queue separately; `src/jobs.py` is in-memory and is not a
  production worker queue.

## Target module map

| Module | Responsibility |
|---|---|
| `src/ingestion/schemas.py` | Versioned extraction, evidence, searchable-unit, and result contracts |
| `src/ingestion/extract.py` | Bounded PDF parsing and typed element normalization |
| `src/ingestion/summarize.py` | Injected text/table and optional vision summary adapters |
| `src/ingestion/service.py` | Orchestrate extraction, sidecar storage, summaries, and Pinecone indexing |
| `src/ingestion/routes.py` | Authenticated document ingestion endpoint(s) |
| `src/documents/service.py` | Catalog/storage lifecycle and revision-safe cleanup |
| `src/vector_store/service.py` | Tenant namespace document upsert/search/delete primitives |
| `src/retrieval/schemas.py` | Access scope, candidates, typed evidence, and response contracts |
| `src/retrieval/service.py` | Authorized namespace fan-out, merge, catalog validation, and evidence resolution |
| `src/retrieval/routes.py` | Authenticated retrieval endpoint |
| `src/chat/service.py` | Consume only authorized resolved evidence; adapt modality for configured model |

## Decisions and unresolved prerequisites

- Preserve one shared Pinecone index and namespace isolation by enterprise and
  department.
- Preserve Supabase as the authoritative identity, membership, document catalog,
  and private object store.
- Default image summarization to disabled until the vision provider/model and
  retention/cost policy are explicitly configured.
- Before implementation, reconcile missing migrations and absent parser/OCR
  modules with the existing `DocumentService` and README contracts. These are
  prerequisites, not reasons to create parallel catalogs or endpoints.
- Decide whether extraction and summarization remain synchronous under measured
  limits. If moved to background processing, persist jobs and checkpoints; do
  not rely on process-local `src/jobs.py` state.

## Implementation verification

- `tests/test_multimodal_ingestion_retrieval.py` verifies ingestion separately,
  retrieval separately, stale-catalog exclusion, empty-scope denial, and the
  local image-only PDF lifecycle using in-memory storage/catalog/vector adapters.
- `python -m compileall -q src tests`, app OpenAPI route checks, and
  `git diff --check` pass.
- A file named `pdf sem6` was not present in the workspace. The local
  `kannada.pdf` contains six image-only pages; it was extracted and stored as
  evidence, then correctly left in `needs_review` because no OCR/vision summary
  provider was configured. The text ingestion/retrieval integration used a
  generated semester-six networks PDF.
- The Supabase CLI and local Postgres server are unavailable in this workspace,
  so SQL migrations and live Supabase/Pinecone operations were not executed.
