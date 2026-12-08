# Adaptive ingestion implementation plan

Status: repository analysis complete; Gate 1 awaiting approval. No ingestion code implemented yet.

## Explorer findings

- `src/ingestion/adaptive_document_ingestion.md` is the specification. Implement inside the existing application, not a new `backend/` project.
- `src/__init__.py` owns the routed FastAPI app (`src:app`); `src/main.py` is an unrelated empty app. Integrate lifespan and routers with the former, and eventually make the latter a compatibility import.
- Ingestion service, schemas, routes and dependencies, document modules and `src/db/__init__.py` are empty. There is no durable ingestion infrastructure or frontend.
- `src/ingestion/temp.py` is an unwired LangChain/PyPDFLoader prototype whose imports are not declared dependencies. Do not extend this alternate-parser path. Replace only after checking callers and compatibility.
- `src/jobs.py` is an in-memory RAG-oriented job dictionary, not a durable queue. Its states and mutable updates do not meet leasing, fencing or recovery requirements.
- Existing tenant identity is the verified Supabase user UUID, resolved via `/auth/v1/user`; preserve this identity and existing auth contracts. Organization memberships are a future expansion, not permission to accept client tenant IDs.
- Azure OpenAI embeddings are implemented; their endpoint/key are not proof of Azure Document Intelligence access. Existing LLM_API_KEY has no provider implementation. No OCR capabilities are verified.
- `pyproject.toml` targets Python >=3.13, not the example's 3.12. Keep the existing runtime unless a compatibility test justifies changing it. PyMuPDF and psycopg are not declared.
- Existing embeddings and Pinecone features remain separate; ingestion must not automatically index or embed documents.
- Baseline: `uv run pytest -q` passes 29 tests. No ingestion tests exist.
- Existing user changes in README.md, .env.example and the specification must be preserved. Do not read or expose real .env credentials.

## Planner DAG

```mermaid
flowchart TD
  G1{{"G1 approve implementation shape"}} --> A["A contracts, limits and fixtures"]
  A --> B["B bounded native CLI and layout"]
  A --> C["C provider capability verification"]
  C --> D["D OCR adapters and mocked contracts"]
  B --> E["E adaptive routing and canonical assembly"]
  D --> E
  E --> G2{{"G2 CLI acceptance"}}
  G2 --> F["F classification, extraction and validation"]
  G2 --> H["H durable tenant storage and jobs"]
  F --> I["I authenticated HTTP and timeline"]
  H --> I
  I --> G3{{"G3 backend acceptance"}}
  G3 --> J["J frontend and audited review"]
  J --> K["K benchmarks and deployment hardening"]
  K --> G4{{"G4 release acceptance"}}
  classDef gate fill:#3a2f1a,stroke:#c9a227,color:#f5e6c8;
  class G1,G2,G3,G4 gate;
```

| Node | Effort | Acceptance evidence |
|---|---|---|
| A | Medium | Versioned models, nullable geometry, safe defaults, synthetic fixture generation; schema round trips |
| B | Expensive | PDF/PNG/JPEG CLI; digital, multicolumn, table, hybrid, blank, rotated/cropped, encrypted, malformed and resource-limit cases; zero network calls |
| C | Medium; externally gated | Current official docs, redacted synthetic smoke evidence, capability matrix; unverified features disabled |
| D | Expensive | Shared bounded httpx client; normalized results; async operation resume; mocked throttling, auth failure, timeout and malformed output |
| E | Expensive | Pure routing, explicit reasons, deduplication, bounded fallback; mixed-document mocked test with no OCR for native pages |
| F | Expensive | Invoice/receipt/PO schemas; Decimal rules, evidence checks, UNKNOWN, prompt-injection fixtures; unsafe outputs require review |
| H | Expensive | PostgreSQL migrations, private storage, transactional quotas, leases/fencing/checkpoints; real DB concurrency and two-tenant negative tests |
| I | Medium | Capped uploads, 202 jobs, tenant-scoped status/events/results/export/corrections; lifespan worker restart tests |
| J | Expensive | New frontend; PDF.js overlays and missing-geometry indicators; corrections preserve originals and rerun validation |
| K | Expensive | Measured benchmark report, non-root image, staging smoke/resource/outage/deletion tests; licensing review |

## Worker implementation boundaries

1. First delivery is A–E: working native CLI and adaptive assembly, with providers disabled unless verified. Use `python -m src.ingestion.native input.pdf` for characterization and a separate pipeline CLI for canonical results. Keep pure modules independent of global application settings so local parsing needs no cloud credentials.
2. Put contracts in `src/ingestion/schemas.py`, limits in an ingestion-specific config module, and native/layout/routing/provider/quality/orchestration modules under `src/ingestion/`. Populate the existing service as the boundary rather than introducing a framework.
3. Verify PyMuPDF API/version compatibility and licensing before pinning it with uv. Open each document once per bounded native subprocess; cap file bytes, pages, dimensions/pixels and elapsed time. Process pages sequentially and preserve native text when table detection fails.
4. Keep OCR credentials distinct from embeddings; use explicit provider enablement, language/geometry capabilities, HTTPS endpoint restrictions, and default-zero paid-call budgets. No live provider invocation without approved credentials, quota and synthetic-document authorization. Mock adapters do not count as provider verification.
5. CLI checkpoints in the first slice are local resumability artifacts, not a claim of durable hosted jobs. Production upload endpoints wait for H. Uncertain billed requests are reconciled or reviewed, not blindly resubmitted.
6. Before H, read database authoring guidance and current Supabase docs, then choose a migration workflow and test database. Preserve per-user tenants initially; scope privileged worker queries explicitly. Deduplication includes tenant, hash, pipeline version and configuration.
7. F uses deterministic extraction first; optional LLM calls are separately verified and budgeted. Reject unknown evidence IDs; a cited block alone is not proof that it supports a value. No automatic approval on critical missing evidence, unknown types or hard validation failures.
8. Add the durable worker through FastAPI lifespan only when persistence exists. Keep existing public contracts stable; do not repurpose the in-memory job helper as a production queue.

## Critic gates

Run `uv run pytest -q` after each phase, retaining the existing 29-test baseline. Add deterministic assertions before manual or live checks. Provider smoke tests and database integration tests are opt-in, separately reported; unavailable credentials or infrastructure are blockers, not passing checks. Record actual timings/memory where measured; report unavailable metrics as N/A.

G2 requires clean synthetic native fixtures and mocked adaptive routing to pass. G3 requires durable recovery, tenant isolation and unsafe-auto-approval tests. G4 requires actual deployment/resource evidence and verified licensing. Pause at each gate for user review.

## Open decisions

- Approve A–E as the first implementation slice, followed by F/H and web integration?
- Provider account entitlements, permitted languages, budget, pricing and endpoint capabilities remain unverified; local environment variable presence is not evidence.
- Organization memberships and a specific frontend/deployment target can be decided before H/J; neither blocks the native CLI.
