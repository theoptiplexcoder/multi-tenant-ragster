# Multilingual RAGAS evaluation implementation plan

## Objective

Evaluate Ragster's existing multilingual retrieval pipeline with the PDFs under `evals/`, preserving the distinction between verified source evidence, indexed evidence, model output and judge output. Do not report unmeasured results.

## Repository inspection and capability inventory

| Capability | Status | Evidence / limitation |
|---|---|---|
| PDF corpus discovery | IMPLEMENTED | `evals/corpus.py` recursively enumerates PDFs, hashes and opens them. |
| English native text extraction | IMPLEMENTED | `src/ingestion/service.py` uses PyMuPDF. |
| Hindi extraction | PARTIALLY_IMPLEMENTED | PDF opens and contains selectable text, but extracted text is legacy-font encoded and not Devanagari. Native retrieval text quality needs correction/OCR evaluation. |
| Kannada OCR | PARTIALLY_IMPLEMENTED | Production ingestion has Sarvam OCR; live keys/ingestion not exercised. Corpus PDF is image-only. |
| Chunking | IMPLEMENTED | Paragraph/word boundary splitter, 1800 characters, 200 overlap; page metadata. |
| Embeddings | IMPLEMENTED | Pinecone integrated `embed` search on `chunk_text`; no Cohere embedding integration was found. Azure OpenAI standalone embeddings route is separate. |
| Pinecone tenant/department namespaces | IMPLEMENTED | Namespace is verified `<enterprise_id>/<department_id>`. |
| Semantic retrieval | IMPLEMENTED | Pinecone document search. |
| Lexical retrieval | NOT_IMPLEMENTED | Requested lexical mode falls back to semantic and emits a warning. |
| Hybrid / RRF | PARTIALLY_IMPLEMENTED | RRF function is called with one semantic result list, so there is no semantic/lexical fusion. |
| Cohere reranking | NOT_IMPLEMENTED | Config has reranking switches but no execution/provider implementation found. |
| Query expansion | NOT_IMPLEMENTED | Query analysis is deterministic and does not expand queries. |
| Query decomposition | PARTIALLY_IMPLEMENTED | Flags complexity, but does not produce subqueries or execute decomposition. |
| LangGraph orchestration | PARTIALLY_IMPLEMENTED | One retrieval round through authorization, query classification, semantic retrieval and RRF. |
| Evidence sufficiency | PARTIALLY_IMPLEMENTED | Returns PARTIAL/NO_RESULTS; no evaluator configured. |
| Corrective retrieval | NOT_IMPLEMENTED | No second round or corrective-query node is connected. |
| Answer generation / citations | NOT_IMPLEMENTED | API returns ranked evidence only; no application answer-generation service or citation response format was found. |
| RAGAS | PARTIALLY_IMPLEMENTED | Dependency pinned to 0.4.4; version-compatible sample field shape is provided. Metric execution is blocked until an answer service and configured judge exist. |
| Existing live isolation evaluation | IMPLEMENTED | `scripts/eval_department_matrix.py` creates a temporary tenant, departments and users, exercises access masks, then scopes cleanup. It is live and costly; not run here. |
| Existing tests | IMPLEMENTED | `tests/test_retrieval.py`, `tests/test_vector_store.py`, `tests/test_auth.py`, `tests/test_enterprise_onboarding.py`, `tests/test_embedding_errors.py`. |

Metadata note: production chunks preserve source filename, chunk number and page number. Stable document IDs and language/department fields are not embedded in chunk metadata; department isolation currently comes from the server-derived Pinecone namespace. Expected source document IDs in the evaluation manifest are evaluation identifiers and cannot be joined to retrieved chunks until ingestion metadata is enriched or a verified filename mapping is used.

## Phases, validation and acceptance

| Phase | Work | Validation / acceptance | Execution result |
|---|---|---|---|
| 1 Corpus discovery | Create stable manifest for every recursive PDF. | Openable PDFs, SHA-256, page count, language and OCR indication recorded. | Implemented. Three source PDFs plus one prepared derivative found. English, Hindi and Kannada represented by filename/content hints. Hindi extracted script mismatch; Kannada image-only. |
| 2 Ground truth | Create source-page-grounded questions; do not use application outputs. | Case checks, review status, no duplicate questions. | 10 initial cases (9 answerable English, 1 unanswerable); all source statements checked against PDF pages. Hindi/Kannada questions excluded until text is legible/transcribed. |
| 3 Isolated environment | Reuse existing temporary-tenant permission matrix. | Run live script with service credentials and ensure cleanup. | Script available; not executed because this requires live Supabase/Pinecone/Sarvam resources. |
| 4 Ingestion | Record production ingestion observations. | Per-page extraction, chunks and provider results. | Offline production parser/chunker inspection run `offline-20261209T071239Z-f7d97d`: English 12/12 pages, 78,614 chars, 50 chunks; Hindi 8/8 pages, 33,712 chars, 21 chunks but zero Devanagari characters; prepared Kannada 8/8 pages, 0 chars/chunks and OCR-required warnings; full Kannada PDF blocked by production 5 MiB upload limit. No OCR/index/provider calls were made. |
| 5 Evidence mapping | Link verified evidence to indexed chunks. | Mapping IDs checked against actual indexed chunks. | BLOCKED pending isolated corpus ingestion. No mappings fabricated. |
| 6 Adapter | Invoke production authenticated retrieval and record actual final evidence/trace. | Explicit live opt-in; failures preserved. | Authenticated retrieval adapter implemented. RAGAS 0.4 collections scorer implemented with injected judge clients and final-context sample fields. Answer-generation adapter blocked because no generation endpoint exists; metric execution not performed. |
| 7 Retrieval evaluation | Deterministic retrieval metric functions and stage traces. | Requires evidence mapping and retrieval traces. | Metrics implemented; measured results pending live ingestion and evidence mapping. Retrieval stages beyond semantic are unavailable. |
| 8 Answer evaluation | RAGAS metrics and oracle-context experiment. | Compare app generation with oracle contexts. | BLOCKED: production answer generation does not exist. |
| 9 Multilingual | Report language pair coverage and scores. | Original-script judge validation. | BLOCKED for Hindi/Kannada ground truth pending OCR/transcription; English seed cases only. |
| 10 Corrective retrieval | Compare initial/final context coverage and termination. | Exercise actual graph rounds. | BLOCKED: current graph has one retrieval round. |
| 11 Ablations | E01–E13 against same corpus/config. | Run supported switches; mark absent capabilities. | Most experiment modes unavailable; E01 semantic is possible. E02 lexical, E03 true hybrid, rerank, query transforms, corrective graph and oracle answer generation are unavailable. |
| 12 Unanswerable | Measure abstention on actual answers. | Explicit response behavior and unsupported answer checks. | One reviewed corpus-scoped example exists; execution blocked with no answer service. |
| 13 Security | Run tenant/department matrix; inspect evidence and downstream inputs. | Zero unauthorized exposure. | Existing script available, live run pending explicit opt-in/credentials. Retrieval namespaces are server-derived. |
| 14 Performance / cost | Capture stage latencies, provider calls, usage and cost. | Report observed values only. | Adapter captures end-to-end retrieval latency. Provider token/cost detail unavailable in current endpoint. |
| 15 CLI/config | Provide repeatable commands and explicit live gate. | Offline commands work; live requires opt-in. | Implemented; live invocation requires `--live`, `RAGSTER_EVAL_LIVE=true`, URL and bearer token. |
| 16 Results | Preserve run manifest/traces/failures. | Re-run traceability and checksums. | Retrieval run storage implemented; ingestion and RAGAS artifacts remain pending their blockers. |
| 17 Report | Generate Markdown from run data. | No placeholders presented as measured metrics. | Minimal retrieval-only report implemented; comprehensive report blocked pending measurements. |
| 18 Regression | Fixed reviewed cases and baseline comparison. | Compare against recorded baseline. | Reviewed seed set exists; no measured baseline yet. |

## Reproduction

```bash
uv run python -m evals.runner discover
uv run python -m evals.runner prepare-dataset
```

Live retrieval requires explicit opt-in:

```bash
RAGSTER_EVAL_LIVE=true RAGSTER_EVAL_BASE_URL=https://... RAGSTER_EVAL_BEARER_TOKEN=... \
  uv run python -m evals.runner evaluate --live --mode smoke
```

The tenant/department isolation smoke path is `uv run python -m scripts.eval_department_matrix`; it creates temporary external resources and cleans them up. Set the existing service-role, Pinecone and OCR credentials first. Do not run it against a production tenant.

## Current execution results and definition-of-done status

- Corpus discovery succeeds; four PDF files are present (one is a prepared subset of the Kannada source).
- Ground truth currently contains 9 reviewed answerable English cases and 1 unanswerable case. The requested 90-case multilingual target is unsupported by currently usable text evidence.
- RAGAS package version was absent from the existing virtual environment; `ragas==0.4.4` is pinned and uv.lock was refreshed. Package installation could not complete inside the network-restricted environment, so metric runtime remains unvalidated.
- Corpus discovery and source-page validation pass. The generated corpus manifest covers all four PDF files and all three expected language labels.
- `tests/test_evals.py` and `tests/test_retrieval.py`: 13 passed. `compileall` passed. An attempted vector-store/full-suite run stalled at the existing threadpool-backed `test_index_stable_ids_and_isolation`; no production code was modified to mask that issue.
- The live CLI opt-in gate was verified to reject execution without explicit `--live` and `RAGSTER_EVAL_LIVE=true`.
- No live provider calls, tenant creation, ingestion, security execution, answer generation, or full-corpus run has been performed. Consequently no evaluation scores or cost claims are reported.
- Definition of done is not yet met: Hindi/Kannada validated ground truth, isolated live ingestion, evidence mapping, app answer generation, RAGAS scoring, and live security/performance results remain blocked.
