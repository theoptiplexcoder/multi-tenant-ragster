# myRag

## Local setup

This FastAPI backend uses Supabase Auth and Postgres for enterprise membership,
Azure OpenAI for standalone embedding endpoints, and one shared Pinecone document
index. Pinecone uses a namespace for each enterprise/department pair and performs
integrated embedding for document indexing and semantic search.

1. If `.env` does not already exist, copy `.env.example` to `.env`.
2. Replace the Pinecone and Supabase placeholders in `.env`, including the
   server-only `SUPABASE_SERVICE_ROLE_KEY`. Never expose that key to a browser.
   Add `SARVAM_API_KEY` for chat. `RAG_SUMMARY_*` is optional and enables
   text/table summaries plus image descriptions through a configured
   OpenAI-compatible text-and-vision endpoint.
3. Azure OpenAI settings are optional and only enable the standalone embedding
   endpoints. Use an Azure OpenAI key and an OpenAI-compatible endpoint ending in
   `/openai/v1/`; Azure Document Intelligence credentials cannot be substituted.
4. Set `PINECONE_INDEX_HOST` to your existing shared document-schema index host.
   Its schema must have a stored string field named `chunk_text` with integrated
   dense embedding (`embed`) enabled. The current `ragster` index already has
   this configuration. Pinecone embeds document text and queries using that
   field's configured model; Azure embedding dimensions do not control this path.
   The application never creates an index per user or creates indexes automatically.
5. Enable Supabase email/password signup and configure email confirmation as
   described below. Apply the migrations in `supabase/migrations/` in filename
   order before using enterprise, document, or retrieval endpoints. They create
   tenant membership, the document/evidence catalog, and private `tenant-pdfs`
   and `tenant-evidence` buckets. The tables enable RLS, deny browser roles, and
   grant the backend service role. Ensure `public` is enabled in Data API exposed
   schemas; new public tables may not be exposed automatically on current
   Supabase projects.
6. Install dependencies and start the app from the repository root:

   ```sh
   uv sync
   uv run uvicorn src:app --reload
   ```

7. In another terminal, start the Vite workspace:

   ```sh
   cd web
   cp .env.example .env
   # Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in .env.
   npm install
   npm run dev
   ```

   Open the Vite URL printed by npm (usually `http://localhost:5173`). Its `/api`
   proxy forwards same-origin session requests to FastAPI. Set `FRONTEND_URL` in
   the backend environment to the app origin; the Supabase Auth redirect allow
   list must include `<FRONTEND_URL>/set-password`. For a production build, run
   `npm run build` in `web/`; FastAPI serves `web/dist` when present.

Open `http://localhost:8000/docs` for the API or `/health` for a health check.
Open `/login` to sign in through the browser. A successful sign-in creates an
HttpOnly session cookie and redirects to the requested local path (or `/app`).
`/app` lists departments available to the current user; `/app/departments/{department_id}`
is restricted to users assigned to that department; `/admin` requires the enterprise
admin role. These pages redirect unauthenticated visitors to `/login`. API callers
can continue using bearer tokens.

Use `src:app`, not `src.main:app`: the latter currently contains an empty app
without the application routers. Settings load `.env` relative to the working
directory; existing process environment variables override its values. Placeholder
values are not working credentials. `.env` is ignored by Git; `.env.example` is
safe to commit only while it contains placeholders.

## Authentication (Supabase Auth)

Set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and the backend-only `SUPABASE_SERVICE_ROLE_KEY` in `.env`. Never commit `.env` or expose the service key to a client. No local JWT signing secret is used.

Users and password hashes are persisted by Supabase in its managed `auth` schema. Enterprise and department memberships live in Postgres tables created by the migration. Email/password signup must be enabled in the Supabase dashboard.

### Signup

```sh
curl -X POST http://localhost:8000/api/v1/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email":"owner@example.com","password":"use-a-strong-unique-password","enterprise_name":"Acme Inc"}'
```

Signup creates the enterprise and makes the registering user its admin. It returns `202` with a generic confirmation message. With email confirmation enabled (recommended), confirm the email before logging in. Configure the Site URL and allowed redirect URLs in Supabase **Authentication > URL Configuration**. Duplicate signup behavior remains generic; it does not create a second enterprise.

The migration does not guess how existing user-owned Pinecone namespaces map to
enterprises. Existing users need explicit enterprise membership backfill before
they can use protected routes, and their old Pinecone data remains under its
original namespace until migrated.

### Login (existing endpoint)

```sh
curl -X POST http://localhost:8000/api/v1/auth/token \
  -d 'username=owner@example.com' \
  --data-urlencode 'password=use-a-strong-unique-password'
```

The OAuth2 `username` field now contains an **email**, not a demo username. The response contains `access_token`, `token_type`, `refresh_token`, and `expires_in`. Send `Authorization: Bearer <access_token>` to protected endpoints. Treat both tokens as secrets.

### Refresh

```sh
curl -X POST http://localhost:8000/api/v1/auth/refresh \
  -H 'Content-Type: application/json' \
  -d '{"refresh_token":"<refresh_token>"}'
```

Store the newly returned refresh token as Supabase rotates refresh tokens.

### Tenant isolation

Each Supabase user belongs to exactly one enterprise. The database enforces one enterprise membership per Auth user. The enterprise UUID is the tenant boundary; each user has an `admin` or `member` role. Members receive explicit department grants, while enterprise admins can access every department. The verified Auth user UUID identifies the user; enterprise and department IDs are resolved server-side and never trusted from caller metadata.

Protected routes verify bearer tokens with Supabase's `/auth/v1/user` endpoint on each request and require a confirmed email. This supports signing-key rotation without trusting a locally decoded JWT. Authentication service failures return `503`; invalid credentials/tokens return `401`.

The old `alice`/`bob` demo accounts and locally signed JWTs are no longer supported. Existing `.env` JWT settings are accepted only for compatibility and are unused.

The `/admin` dashboard supports creating departments, inviting users into the enterprise, listing members, and setting a member's department grants. The same operations are available through `/api/v1/enterprise`. A user may belong to one enterprise only.

## Tenant and user onboarding

The `/onboard` page creates a tenant admin and organization workspace. Users do
not self-register: tenant admins invite members from `/admin`, assign department
access, and Supabase sends an invitation email whose link opens the password
setup page. Members can request a password reset at `/forgot-password`; the
email link returns to `/set-password`. Configure the Supabase invite and reset
email templates and allow the frontend origin in Supabase Auth URL settings.

The workspace at `/app` groups authorized PDFs by department. Select a document
to show it in the PDF.js viewer; ask questions in the center chat panel. Drag
the vertical handles to resize the library, chat, and viewer. Tenant admins can
upload PDFs into a specific department from the library tree; selecting multiple
files adds them to a sequential queue with per-file status and retry. Admins can
manage departments, invitations, and department grants from `/admin`.

## Document storage and tenant isolation

All vector-store endpoints use the Pinecone **Documents API**. Documents contain
`_id`, `chunk_text`, and `ragster_metadata` (JSON-encoded application metadata).
Caller metadata cannot overwrite document fields or select a tenant. Writes are
batched in groups of at most 16 and every accepted-document count is checked.
Upsert replaces an existing document with the same deterministic tenant-scoped ID.

Every write, search, and count uses a namespace derived from the verified enterprise
and an authorized department in one shared index. Requests specify `department_id`,
which is checked against the caller's resolved grants. Search uses an `embed` scoring clause on `chunk_text`; no raw
vector writes or vector queries are used. Counts use namespace statistics.
Writes, search visibility, and counts are eventually consistent: an immediate
search/count after indexing can lag. Existing data in other namespaces is not
moved or modified. Existing documents without `ragster_metadata` return empty
application metadata.

## Customer chat (RAG)

`POST /api/v1/chat` retrieves evidence from only the authenticated user's
authorized enterprise departments, then generates a grounded answer with
Sarvam's `sarvam-105b` through the official `langchain-sarvam` integration.
Configure `SARVAM_API_KEY` on the server. The response includes the answer,
source chunk/document metadata, retrieval status, and trace ID. If retrieval
returns no evidence, chat returns a clear no-answer response without asking the
model to guess. Recent conversation context can be passed as a list of strings.

The Vite workspace at `/` includes role-aware chat, department management,
document libraries, and tenant member access. Members can read and chat over
only their authorized departments. Tenant admins can invite users by email,
assign department access, and manage department PDFs.

PDF originals and extracted image evidence are stored in private Supabase Storage
buckets. `GET /api/v1/documents`
lists available PDFs; the document API also supports upload, authenticated
download, title changes, replacement, soft delete, restore, and retry. Deleted
PDFs remain in private storage for recovery, while their Pinecone chunks are
removed from retrieval. Apply the new migration before using these routes.

```sh
curl -X POST http://localhost:8000/api/v1/chat \
  -H 'Authorization: Bearer <access_token>' \
  -H 'Content-Type: application/json' \\
  -d '{"query":"What is our return policy?","conversation_context":[]}'
```

## Document ingestion and retrieval

`POST /api/v1/documents/ingest` (also available as `/api/v1/documents/upload`)
accepts a PDF and `department_id` as multipart form fields. Uploads are limited
to 5 MB and 50 pages. The backend extracts selectable page text, table rows,
and embedded images. Text and tables are indexed directly; when all
`RAG_SUMMARY_API_KEY`, `RAG_SUMMARY_BASE_URL`, and `RAG_SUMMARY_MODEL` settings
are configured, the endpoint also creates bounded text/table summaries and
vision descriptions. The configured model must accept image inputs for figure
summaries. Original evidence remains in private Supabase storage/catalog records;
Pinecone contains searchable text and stable evidence references only.

Without a summary provider, image files are retained privately and the document
is marked `needs_review` with a warning. Image-only/scanned PDFs do not get OCR
by the default native parser. Set `RAG_UNSTRUCTURED_HIRES_ENABLED=true` to opt in
to Unstructured high-resolution layout/OCR extraction (requires its PDF system
dependencies and may use substantial CPU/memory). A vision-capable summary
provider can also make figures searchable. Review unusual table layouts and
generated summaries against the original PDF.

Example:

```sh
curl -X POST http://localhost:8000/api/v1/documents/ingest \
  -H 'Authorization: Bearer <access_token>' \
  -F 'department_id=<authorized_department_id>' \
  -F 'file=@report.pdf'
```

`POST /api/v1/retrieval` searches only the signed-in user's authorized department
namespaces. It validates each Pinecone result against the active Supabase
document revision and evidence catalog before returning original text/table
evidence. Request JSON accepts only the query and result count; tenant and
department scope come from the authenticated principal.

```sh
curl -X POST http://localhost:8000/api/v1/retrieval \
  -H 'Authorization: Bearer <access_token>' \
  -H 'Content-Type: application/json' \
  -d '{"query":"How does TCP congestion control work?","k":8}'
```

## Tests

```sh
uv sync
uv run python -m pytest -q
```

The multimodal ingestion/retrieval test uses a generated PDF and in-memory
catalog/vector adapters; it does not contact Supabase, Pinecone, or an LLM
provider. Provider-backed summaries and remote storage/index behavior require a
separately configured deployment smoke test.
