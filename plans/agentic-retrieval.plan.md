# Ragster retrieval subsystem implementation plan

Updated: 2026-12-09. Scope: retrieval only. This plan records current repository evidence; unimplemented provider, authorization, and evaluation capabilities are not inferred. Retrieval telemetry is explicitly deferred at the user's request.

## Phase 0 — Repository audit and baseline

- **Objective:** Record current retrieval behavior before changing it.
- **Existing implementation findings:** `src/vector_store/routes.py` accepts a department ID then checks it against `CurrentPrincipal.department_ids`; it forms a Pinecone namespace as `<enterprise_id>/<department_id>`. `VectorStoreService.search` in `src/vector_store/service.py` calls Pinecone document search with integrated embedding against `chunk_text`, requests `top_k`, and returns content, JSON `ragster_metadata`, similarity score and chunk ID. The existing UI requests up to 10 results; service default is 4 and max is 100. One shared configured Pinecone index is used. No explicit query embedding model/dimension is configured for this search path; Pinecone integrated embedding is configured by the existing index. `src/embeddings/service.py` separately calls Azure OpenAI and is not used by Pinecone retrieval.
- **Capability classification:** Current semantic retrieval, tenant/department namespace isolation, verified identity and membership resolution: **IMPLEMENTED**. Lexical/BM25, RRF, Cohere reranking, query LLM, document ACL/lifecycle/version authority, cache, retrieval evaluation: **NOT_IMPLEMENTED**. End-to-end permission revision/fingerprint and document permission metadata: **BLOCKED** on missing authoritative data and APIs. Query failure handling is provider exception propagation: **PARTIALLY_IMPLEMENTED**.
- **Required changes:** None for audit. Baseline suite and metrics should be captured before behavioral rollout; no pre-change test or retrieval metric run was available at audit time.
- **Files affected:** `src/vector_store/routes.py`, `src/vector_store/service.py`, `src/vector_store/schemas.py`, `src/vector_store/dependencies.py`, `src/auth/dependencies.py`, `src/auth/service.py`, `src/auth/schemas.py`, `src/ingestion/routes.py`, `src/ingestion/service.py`, `pyproject.toml`, `uv.lock`, `tests/test_vector_store.py`.
- **Dependencies:** Repository inspection.
- **Validation procedure:** Inspect call graph/config/schemas/tests; run existing tests to establish a post-audit executable baseline. Live retrieval metrics require configured provider credentials and a labeled dataset.
- **Acceptance criteria:** Existing behavior and absent capabilities explicitly documented.
- **Implementation status:** COMPLETE (audit only; baseline metrics not established).
- **Recorded validation evidence:** Source inspection completed. Baseline tests and metrics: pending; no metrics are claimed.

## Phase 1 — Retrieval contracts and configuration

- **Objective:** Define validated request, access, candidate, assessment and result contracts with bounded configuration.
- **Existing implementation findings:** Existing API models cover only `Chunk`, `SearchRequest`, and raw `SearchMatch`; there are no graph contracts.
- **Required changes:** Add Pydantic retrieval contracts and a centralized bounded config; derive access scope only from verified principal context.
- **Files affected:** `src/retrieval/schemas.py`, `src/retrieval/config.py`, `src/retrieval/routes.py`.
- **Dependencies:** Existing Pydantic; trusted `CurrentPrincipal` dependency.
- **Validation procedure:** Schema and config tests including malformed fields, bounds, and serialization.
- **Acceptance criteria:** Retrieval nodes share validated contracts; tenant and user identity are excluded from payload.
- **Implementation status:** IMPLEMENTED.
- **Recorded validation evidence:** Serialization and config bounds exercised by the offline retrieval test suite; `tests/test_retrieval.py` passed (9 tests at final run, see log).

## Phase 2 — Multi-tenant authorization and access filtering

- **Objective:** Prevent unauthorized department data from entering or leaving the retrieval workflow.
- **Existing implementation findings:** Verified `enterprise_id`, `user_id`, role, and department memberships exist. Pinecone namespace includes enterprise and department. Candidate metadata is a caller-provided JSON string. No authoritative document ACL, approval, deleted/processed lifecycle state, version record, or permission revision exists. No retrieval cache exists.
- **Required changes:** Build scope only from verified principal, search each authorized namespace in bounded batches, fail closed for empty scope or requested document-level restrictions that cannot be checked against authoritative metadata.
- **Files affected:** `src/retrieval/routes.py`, `src/retrieval/schemas.py`, `src/retrieval/workflow/graph.py`.
- **Dependencies:** Existing membership service. Missing document authorization metadata blocks document-level filters.
- **Validation procedure:** Verify unauthorized namespace omission and fail-closed behavior for empty scope and unresolved document restrictions; API tests for authenticated scope construction.
- **Acceptance criteria:** No candidate from an ungranted department reaches ranking. Document-level lifecycle restrictions remain explicitly blocked until authoritative metadata exists.
- **Implementation status:** PARTIALLY_IMPLEMENTED; department namespace enforcement implemented. General document-level permissions/lifecycle controls remain BLOCKED and requests carrying document-ID restrictions fail before search.
- **Recorded validation evidence:** Empty-scope and unsupported document restriction fail-closed tests pass; each search namespace is derived from trusted scope. Cross-tenant external provider test remains unimplemented because namespace scoping is the current provider boundary.

## Phase 3 — LangGraph workflow foundation

- **Objective:** Wrap existing search in request-local StateGraph orchestration.
- **Existing implementation findings:** No LangGraph dependency or workflow existed.
- **Required changes:** Add LangGraph, typed state, compile reusable graph, wrap existing semantic search.
- **Files affected:** `pyproject.toml`, `uv.lock`, `src/retrieval/workflow/state.py`, `src/retrieval/workflow/graph.py`, `src/retrieval/service.py`, `src/retrieval/dependencies.py`.
- **Dependencies:** LangGraph StateGraph and existing VectorStoreService.
- **Validation procedure:** Graph compilation, async invocation, independent request state, exceptions, and regression comparison against existing search.
- **Acceptance criteria:** Graph calls existing service without changing its indexing or retrieval implementation.
- **Implementation status:** IMPLEMENTED.
- **Recorded validation evidence:** LangGraph 1.3.0 added to project/lock; graph async invocation and output tested through the retrieval test suite. Graph is cached once for the process. Per-request graph state is created in `retrieve`.

## Phase 4 — Query analysis

- **Objective:** Deterministically route basic query classes without altering access scope.
- **Existing implementation findings:** No query classifier or configured chat/LLM provider interface.
- **Required changes:** Add conservative deterministic identifier/comparative/multipart/historical classification; language script hint only.
- **Files affected:** `src/retrieval/query_analysis.py`, `src/retrieval/workflow/graph.py`.
- **Dependencies:** None. Semantic LLM classification is blocked until a provider interface is added.
- **Validation procedure:** Fixtures for supported scripts, identifiers, comparisons and historical preference.
- **Acceptance criteria:** Valid predictable analysis; original query retained.
- **Implementation status:** PARTIALLY_IMPLEMENTED.
- **Recorded validation evidence:** Exact identifier, comparative query and Kannada/Hindi script-hint fixture tests pass. Language detection is not NLP language identification and no LLM is called.

## Phase 5 — Query expansion and decomposition

- **Objective:** Recover vocabulary mismatch and decompose multi-part queries under strict bounds.
- **Existing implementation findings:** No LLM provider interface for query transformation.
- **Required changes:** Add structured transformation adapter only when a provider exists; preserve original query and execution budgets.
- **Files affected:** Planned `src/retrieval/query_transform.py`, `src/retrieval/workflow/graph.py`.
- **Dependencies:** Existing configured LLM adapter; currently absent.
- **Validation procedure:** Query drift, duplicate normalization, invalid output, multilingual transformation tests.
- **Acceptance criteria:** Measured recall improvement with bounded query generation.
- **Implementation status:** BLOCKED — repository has no configured query-analysis LLM provider.
- **Recorded validation evidence:** No implementation or metrics claimed.

## Phase 6 — Semantic retrieval

- **Objective:** Wrap existing authorized Pinecone semantic search.
- **Existing implementation findings:** Existing Pinecone integrated text embedding search with `chunk_text`; model and dimension are index-side; current `k` bounded to 100.
- **Required changes:** Map existing SearchMatch to structured candidate while retaining rank, score and metadata.
- **Files affected:** `src/retrieval/workflow/graph.py`, `src/retrieval/schemas.py`.
- **Dependencies:** Existing Pinecone integrated embedding index.
- **Validation procedure:** Mock mapping, empty results, failures, department namespace tests. Live quality metrics need labeled data/provider configuration.
- **Acceptance criteria:** Reproducible candidate mapping, no ingestion embedding changes.
- **Implementation status:** IMPLEMENTED for adapter behavior.
- **Recorded validation evidence:** Mocked async retrieval verifies authorized department namespaces, candidate metadata mapping, partial/unverified status and provider failure behavior. No live quality metric claimed.

## Phase 7 — Lexical retrieval

- **Objective:** Exact terminology and keyword retrieval.
- **Existing implementation findings:** No BM25 or keyword index/service; no Cohere package.
- **Required changes:** Reuse a lexical provider if added by the application; implement equivalent namespace permission filtering.
- **Files affected:** Future `src/retrieval/strategies/lexical.py` and tests.
- **Dependencies:** A lexical corpus/index, absent currently.
- **Validation procedure:** Identifier, numeric, multilingual exact match fixtures and auth parity.
- **Acceptance criteria:** Measurable exact-match retrieval benefit.
- **Implementation status:** BLOCKED — no existing lexical search capability; introducing separate search infrastructure is outside current repository capabilities.
- **Recorded validation evidence:** None; semantic fallback is explicitly marked in warnings.

## Phase 8 — Hybrid retrieval and RRF

- **Objective:** Fuse semantic and lexical rankings.
- **Existing implementation findings:** No RRF or lexical provider.
- **Required changes:** Add deterministic RRF and preserve provenance once lexical candidate list exists.
- **Files affected:** `src/retrieval/fusion.py`, `src/retrieval/workflow/graph.py`.
- **Dependencies:** Lexical strategy.
- **Validation procedure:** Deterministic ranks, duplicate suppression, partial provider failure and comparison dataset.
- **Acceptance criteria:** Correct fusion and measured uplift.
- **Implementation status:** PARTIALLY_IMPLEMENTED — RRF helper is implemented and deterministic, graph has only semantic input; hybrid retrieval BLOCKED on lexical provider.
- **Recorded validation evidence:** RRF ordering/provenance fixture test passes; no measured uplift claimed.

## Phase 9 — Candidate deduplication

- **Objective:** Remove duplicate candidates before ranking while preserving independent evidence.
- **Existing implementation findings:** Stable chunk IDs are available; duplicate-content hash or overlap metadata is not.
- **Required changes:** Deduplicate identical `(department, chunk_id)` candidates and preserve query provenance. Near-duplicate content matching remains disabled until measurable.
- **Files affected:** `src/retrieval/workflow/graph.py`, `src/retrieval/fusion.py`, `tests/test_retrieval.py`.
- **Dependencies:** Existing candidate IDs.
- **Validation procedure:** Identical IDs, same IDs in separate departments, and distinct candidate tests.
- **Acceptance criteria:** Duplicate IDs within a department do not double count; other department evidence remains distinct.
- **Implementation status:** IMPLEMENTED for exact IDs; content and overlap deduplication not implemented.
- **Recorded validation evidence:** RRF test verifies department-specific identity; retrieval graph keeps one candidate per `(department, chunk_id)`.

## Phase 10 — Authority-aware and version-aware retrieval

- **Objective:** Prefer current authoritative documents when query intent permits.
- **Existing implementation findings:** Pinecone chunk metadata is a caller-provided JSON string. The only Supabase migration found defines enterprise and department membership; no document registry/version/ACL schema exists. There are no authoritative approval, deletion, searchable-state, effective-date or authority fields.
- **Required changes:** Define and consume a source-of-truth document registry before ranking: stable document ID, tenant, department, approval/searchability/deletion lifecycle, version ID/number, effective interval, supersession/current marker, authority class, and optional user/role ACLs. Query this metadata by trusted scope and candidate IDs. Remove candidates whose metadata is missing, stale, unapproved, deleted, or unauthorized. For time-sensitive queries, choose current or historical versions only from recorded dates and versions. Do not rely on `ragster_metadata` for ACL decisions. Index filterable tenant/department/document/version/lifecycle metadata only if the existing Pinecone document schema supports it; otherwise retain a mandatory authoritative database authorization/eligibility check before reranking or returning content.
- **Files affected:** Future retrieval metadata repository/authorization adapter and `src/retrieval/ranking.py`, schema changes, tests. Authoritative schema and its lifecycle writer are prerequisites in the document metadata subsystem and must be coordinated separately; no parser, chunking, OCR, or ingestion redesign is part of this retrieval plan.
- **Dependencies:** A product-approved document visibility policy and authoritative metadata contract. Missing today.
- **Validation procedure:** Fixtures and integration tests for tenant, department, user/role ACL, public/restricted visibility, pending/unapproved, deleted, unprocessed, revoked grant, current/historical versions, missing metadata, stale Pinecone entries, and conflicting authority. Assert rejected content never reaches Cohere or the result.
- **Acceptance criteria:** Exclusion is a hard filter; no guessed version or authority values.
- **Implementation status:** BLOCKED — metadata source/schema is missing.
- **Recorded validation evidence:** None; fields remain optional and no authority contribution is applied.

## Phase 11 — Cohere reranking

- **Objective:** Improve candidate order with query-document relevance.
- **Existing implementation findings:** `.env` contains `CO_RERANKER_ENDPOINT` and `CO_RERANKER_API_KEY` (presence confirmed without reading values). Neither is mapped in `src/config.py`; there is no Cohere client, reranking adapter, or graph call. Cohere's current API documentation lists multilingual Rerank 5 and explicitly lists Hindi (`hi`) and Kannada (`kn`) as supported, while noting performance varies by language. The configured endpoint's deployed model/version is not yet verified.
- **Required changes:** Add optional validated settings for those exact environment names and a configured model identifier only if the endpoint contract requires it. Implement a small async adapter using existing `httpx` unless the configured deployment requires an SDK. Keep secrets out of logs. Validate endpoint path, auth scheme, model ID and request/response contract against the configured endpoint. Send only candidate content already authorized by Phase 2/10. Cap input candidate count, preserve original ranks, include title/section context only when available, and validate returned indices/scores before applying ranks. Call Cohere with the original user query; retain subquery coverage when later decomposition exists. On timeout/provider/malformed response, preserve prior authorized ranking and add a degraded warning.
- **Files affected:** `src/config.py`, `.env.example` (names/placeholders only), `src/retrieval/config.py`, planned `src/retrieval/reranking.py`, `src/retrieval/workflow/graph.py`, `tests/test_reranking.py`.
- **Dependencies:** Existing endpoint and key are configured locally; no new embedding provider or workflow framework. Confirm actual deployed Cohere model/API shape before enabling by default.
- **Validation procedure:** Mock empty, malformed, out-of-range, duplicate-index, timeout and HTTP failure responses. Verify unauthorized candidates are excluded before the adapter call. Using a fixed candidate pool, compare before/after reranking on the retrieval eval set; report nDCG@10, MRR@10 and Recall@K, separately for English, Hindi, Kannada and Telugu. Run one explicitly configured live smoke/evaluation only after offline tests pass.
- **Acceptance criteria:** Correctly validated ordering and original provenance retained; safe fallback; measurable held-out ranking improvement or documented no-improvement decision.
- **Implementation status:** NOT_IMPLEMENTED (credentials/endpoint variables exist but application integration does not).
- **Recorded validation evidence:** No reranking score or ranking uplift is currently claimed.

## Phase 12 — Adaptive retrieval strategy routing

- **Objective:** Route query characteristics to the least costly usable strategy.
- **Existing implementation findings:** Only semantic retrieval exists. Deterministic query classification exists; lexical retrieval is missing.
- **Required changes:** Retain auto-selection heuristics and explicit requested mode. Hybrid/lexical requests are visibly degraded to semantic until a lexical provider exists.
- **Files affected:** `src/retrieval/query_analysis.py`, `src/retrieval/workflow/graph.py`, tests.
- **Dependencies:** Lexical strategy for true adaptive choice.
- **Validation procedure:** Classifier fixtures and route selection; compare with always-hybrid only after a benchmark corpus/provider exists.
- **Acceptance criteria:** Routing never expands permissions and degraded execution is represented in warnings.
- **Implementation status:** PARTIALLY_IMPLEMENTED.
- **Recorded validation evidence:** Exact-ID/comparative strategy fixtures pass; requested lexical/hybrid modes produce an explicit semantic-fallback warning in workflow.

## Phase 13 — Evidence sufficiency evaluation

- **Objective:** Determine query aspect coverage, conflicts and missing evidence.
- **Existing implementation findings:** No configured LLM provider interface for structured semantic evaluation.
- **Required changes:** Add validated evaluator adapter; keep document text as untrusted input and validate all returned IDs against authorized candidate set.
- **Files affected:** Future `src/retrieval/evidence.py`, workflow and tests.
- **Dependencies:** Existing configured LLM provider; absent.
- **Validation procedure:** Complete/partial/contradictory/irrelevant/multilingual and injection fixtures; live evaluation only with configuration.
- **Acceptance criteria:** Reliable labeled classification; no answer generation; invalid IDs rejected.
- **Implementation status:** PARTIALLY_IMPLEMENTED — deterministic empty/nonempty distinction only; semantic sufficiency is BLOCKED.
- **Recorded validation evidence:** Results with candidates are always `PARTIAL` and explicitly marked unverified; empty retrieval is `NO_RESULTS`. No `SUFFICIENT` result is produced.

## Phase 14 — Corrective and iterative retrieval

- **Objective:** Retrieve missing evidence through a bounded corrective loop.
- **Existing implementation findings:** No evidence evaluator can identify missing aspects or generate corrective queries.
- **Required changes:** Add conditional retry edges only after a validated assessment provider exists; retain candidates and terminate on limits/no new evidence.
- **Files affected:** Future `src/retrieval/workflow/graph.py`, state, tests.
- **Dependencies:** Phase 13 semantic evidence assessment and query transformation.
- **Validation procedure:** Success, no-new-evidence, repeated query, timeout and budget exhaustion fixtures.
- **Acceptance criteria:** Explicitly bounded rounds and query count; no unbounded retry.
- **Implementation status:** BLOCKED — semantic corrective-query source absent. Current graph executes one round only.
- **Recorded validation evidence:** One-round query budget and global timeout are configured/tested; no corrective loop is claimed.

## Phase 15 — Final evidence construction

- **Objective:** Return traceable authorized evidence without generating an answer.
- **Existing implementation findings:** Existing vector API returns raw chunk and score; retrieval contract and response are new.
- **Required changes:** Return ranked candidates with content and available metadata; avoid fabricating absent title/page/version values.
- **Files affected:** `src/retrieval/schemas.py`, `src/retrieval/service.py`, `src/retrieval/routes.py`.
- **Dependencies:** Existing Pinecone candidate metadata and verified principal.
- **Validation procedure:** JSON serialization, source field preservation, status, fail-closed document restrictions and endpoint schema.
- **Acceptance criteria:** Response contains evidence and metadata only; no generated answer.
- **Implementation status:** IMPLEMENTED for current metadata fields.
- **Recorded validation evidence:** Retrieval result JSON serialization and FastAPI OpenAPI path `/api/v1/retrieval` validated; mocked evidence carries chunk content/page metadata.

## Phase 16 — Retrieval telemetry (deferred)

- **Objective:** None in this implementation cycle; user said retrieval telemetry is not needed now.
- **Existing implementation findings:** Retrieval returns a per-request trace ID as response provenance, but does not emit stage telemetry.
- **Required changes:** Do not add stage metrics, provider usage/cost instrumentation, trace exporters, or telemetry infrastructure now. Keep the response trace ID only.
- **Files affected:** None.
- **Dependencies:** Revisit only if explicitly requested.
- **Validation procedure:** Ensure no telemetry backend or sensitive-content logging is introduced as part of retrieval work.
- **Acceptance criteria:** No runtime retrieval telemetry is added.
- **Implementation status:** DEFERRED at user's request.
- **Recorded validation evidence:** Source inspection confirms no retrieval telemetry module/backend was added.

## Phase 17 — Retrieval evaluation and benchmarking

- **Objective:** Compare retrieval strategies and security outcomes reproducibly.
- **Existing implementation findings:** No retrieval dataset, RAGAS, or IR benchmark harness exists. Tests are API/unit tests and provider mocks. Public benchmarks cover useful parts of this problem but cannot test Ragster's private policies, role grants, department ACLs, document lifecycle, versions, or chunking.
- **Dataset recommendation:** Make a small Ragster-owned, access-controlled benchmark the release gate. Use **MIRACL** as the primary public multilingual retrieval benchmark slice: its native-speaker queries have passage-level qrels, public corpora and baselines; use its development splits for Hindi and Telugu, and add selected English for regression. It is monolingual Wikipedia retrieval, so use it for language/general retrieval checks and fixed-pool Cohere reranking, not as a substitute for organizational-policy evaluation. MIRACL does not include Kannada. Add **XOR-TyDi XOR-Retrieve** as a cross-lingual challenge set (non-English question to English passage retrieval); its seven languages include Telugu, but its task/metrics and English-Wikipedia corpus are not the same as Ragster's business-document use. The dataset authors identify academic-resource limitations and its license is CC BY-SA 4.0, so review terms before redistribution. **Mr. TyDi** is an optional secondary check for monolingual retrieval and BM25 reproducibility; it covers 11 languages including Telugu, has Apache 2.0 licensing and released BM25 indexes, but is less aligned than MIRACL for Hindi and does not cover Kannada. Public benchmark language/domain mismatch must be reported.
- **Dataset references and terms:** [MIRACL project and language/split statistics](https://project-miracl.github.io/), [MIRACL repository, qrels format, baselines and Apache-2.0 license](https://github.com/project-miracl/miracl), [XOR-TyDi official data, tasks, limitations and CC BY-SA 4.0 terms](https://nlp.cs.washington.edu/xorqa/), [Mr. TyDi languages, Apache-2.0 terms and BM25 indexes](https://github.com/castorini/mr.tydi).
- **Reranker documentation:** [Cohere Rerank API/model docs](https://docs.cohere.com/docs/rerank) and [language/model guidance](https://docs.cohere.com/docs/rerank-overview). Current documentation lists Rerank 5 multilingual variants and lists Hindi and Kannada; verify the configured endpoint's deployed model rather than assuming it is Rerank 5.
- **Required changes:** Build a versioned evaluation manifest with query ID/text/language/category, tenant+trusted access fixture, expected relevant chunk/document IDs with graded relevance, expected answerability, expected prohibited IDs, source dataset/license, dataset version and qrels provenance. Keep public data external or in a documented download/cache location rather than committing large corpora or customer data. Create a private set initially stratified across English, Hindi, Kannada and Telugu; include exact policy IDs/numbers, paraphrase/conceptual, mixed-script/code-mixed, comparative/multipart, historical, unanswerable, and unauthorized-document cases. Have fluent reviewers judge policy evidence; use independent double-judgment and adjudication for a held-out slice. Hold out evaluation queries/documents from any future tuning.
- **Experiment sequence:** E00 existing Pinecone semantic baseline; E01 fixed candidate pool before reranking; E02 same candidates after Cohere; later E03 lexical-only, E04 hybrid/RRF, E05 authorized metadata/version filters, E06 adaptive routing, E07 evidence evaluation and E08 corrective retrieval. Use identical query set, candidate pool and query-time document access in paired comparisons. Do not compare reranker impact when candidate generation differs.
- **Metrics and validation:** Candidate stage Recall@30 and HitRate@30; final Precision@8, MRR@10 and nDCG@10. Report per language and query class plus macro average (no micro-only aggregate). For Cohere, compare paired nDCG@10/MRR@10 on the same top-30 pool; report Recall@30 unchanged as a candidate-stage ceiling. Security: unauthorized retrieval/exposure rate must be exactly zero; separately test denied docs are not sent to Cohere. Report answerability/sufficiency only once a validated evaluator exists. Use fixed, deterministic offline fixtures and standard IR metric code first; RAGAS retrieval metrics may be added later if they answer a specific evaluation need. Measure end-to-end runtime in benchmark runs only if useful; do not add runtime retrieval telemetry.
- **Files affected:** Planned `tests/retrieval/evaluation/` manifests and runners, metric helpers, report output, and selected `tests/test_*.py` security fixtures. Add no framework just to read static qrels/JSONL.
- **Dependencies:** Dataset download/terms review; native-speaker or fluent organizational reviewers; approved relevance judgments. Live endpoint run needs configured Cohere endpoint/model.
- **Acceptance criteria:** Reproducible per-language report with version/config/date, baseline and reranker comparisons, confidence intervals for paired changes where sample size allows, zero unauthorized results, no invented values. Public scores and private Ragster scores are reported separately.
- **Implementation status:** PLAN READY; blocked until datasets are acquired and in-domain judgments are authored.
- **Recorded validation evidence:** Web audit completed. No dataset has been downloaded and no evaluation result is claimed.

## Current implementation summary

Implemented foundation: Pydantic retrieval contracts/config, `RetrievalService`, compiled LangGraph StateGraph, authenticated API endpoint, existing Pinecone semantic adapter, candidate rank fusion helper, deterministic query heuristics, and trace ID. All stages remain in retrieval scope; no answer generation exists. Outstanding work is gated by missing lexical search, document ACL/lifecycle/version metadata, LLM/Cohere application adapters, and labeled evaluation data. Cohere endpoint/key variables exist in `.env` but are not consumed. Runtime retrieval telemetry is deferred.

## Validation log

- Initial audit: code inspection only, complete.
- Baseline test suite: not run before implementation; cannot claim a pre-change baseline.
- Targeted post-implementation validation: `LANGCHAIN_TRACING_V2=false UV_CACHE_DIR=/tmp/ragster-uv-cache uv run --no-sync pytest -q tests/test_retrieval.py` — **9 passed**.
- Syntax validation: `uv run --no-sync python -m compileall -q src/retrieval` — passed.
- Full regression suite: attempted, but blocked at the first FastAPI `TestClient` startup in this environment. A minimal `TestClient(FastAPI())` also blocks in `starlette.testclient.TestClient.__enter__` waiting for the AnyIO portal task; this is before any retrieval request. No full-suite result is claimed.
- Live provider evaluation: not run; no explicit evaluation dataset/configuration established.
- Live provider evaluation: not run; no explicit evaluation dataset/configuration established.
