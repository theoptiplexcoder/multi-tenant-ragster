# myRag

## Local setup

This FastAPI backend uses Supabase for authentication, Azure OpenAI for the
standalone embedding endpoints, and one shared Pinecone document index with a
separate namespace per tenant. Pinecone performs integrated embedding for document
indexing and semantic search. Document and
ingestion modules are currently scaffolding.

1. If `.env` does not already exist, copy `.env.example` to `.env`.
2. Replace the Azure, Pinecone, and Supabase placeholders in `.env`. Comments in
   the template explain each value. `LLM_API_KEY` is required by configuration but
   currently unused, so its placeholder can remain.
3. Use your Azure **deployment name** for `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`.
   `AZURE_OPENAI_ENDPOINT` must be the OpenAI-compatible base URL ending in
   `/openai/v1/`, because the service uses `AsyncOpenAI`, not `AsyncAzureOpenAI`.
4. Set `PINECONE_INDEX_HOST` to your existing shared document-schema index host.
   Its schema must have a stored string field named `chunk_text` with integrated
   dense embedding (`embed`) enabled. The current `ragster` index already has
   this configuration. Pinecone embeds document text and queries using that
   field's configured model; Azure embedding dimensions do not control this path.
   The application never creates an index per user or creates indexes automatically.
5. Enable Supabase email/password signup and configure email confirmation as
   described below. No service-role key, database URL, or JWT secret is needed.
6. Install dependencies and start the app from the repository root:

   ```sh
   uv sync
   uv run uvicorn src:app --reload
   ```

Open `http://localhost:8000/docs` for the API or `/health` for a health check.
Use `src:app`, not `src.main:app`: the latter currently contains an empty app
without the application routers. Settings load `.env` relative to the working
directory; existing process environment variables override its values. Placeholder
values are not working credentials. `.env` is ignored by Git; `.env.example` is
safe to commit only while it contains placeholders.

## Authentication (Supabase Auth)

Set `SUPABASE_URL` and `SUPABASE_ANON_KEY` in `.env` (see `src/config.py` for the other application settings). Never commit `.env`. No service-role key or local JWT signing secret is needed for authentication.

Users and password hashes are persisted by Supabase in its managed `auth` schema, not in application memory or a public password table. No custom SQL migration is required. Email/password signup must be enabled in the Supabase dashboard.

### Signup

```sh
curl -X POST http://localhost:8000/api/v1/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email":"owner@example.com","password":"use-a-strong-unique-password"}'
```

Returns `202` with a generic confirmation message. With email confirmation enabled (recommended), confirm the email before logging in. Configure the Site URL and allowed redirect URLs in Supabase **Authentication > URL Configuration** so the confirmation link lands on your application. Duplicate signup behavior is intentionally generic to avoid email enumeration. Supabase enforces email identity uniqueness; a duplicate signup does not create another tenant.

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

Each Supabase user is exactly one tenant: **`tenant_id = auth.users.id`** (the immutable UUID). The verified email is exposed as the principal's `username`. Email changes retain the same tenant ID; deleting and recreating a user creates a new tenant. Tenant identity never comes from user-editable metadata or request input.

Protected routes verify bearer tokens with Supabase's `/auth/v1/user` endpoint on each request and require a confirmed email. This supports signing-key rotation without trusting a locally decoded JWT. Authentication service failures return `503`; invalid credentials/tokens return `401`.

The old `alice`/`bob` demo accounts and locally signed JWTs are no longer supported. Existing `.env` JWT settings are accepted only for compatibility and are unused.

For future tenant-owned database tables, enable RLS and restrict each row using `(select auth.uid()) = tenant_id`, where `tenant_id` is a UUID. Derive tenant namespaces for vector storage and jobs from `CurrentPrincipal`, never from client-supplied tenant IDs.

## Document storage and tenant isolation

All vector-store endpoints use the Pinecone **Documents API**. Documents contain
`_id`, `chunk_text`, and `ragster_metadata` (JSON-encoded application metadata).
Caller metadata cannot overwrite document fields or select a tenant. Writes are
batched in groups of at most 16 and every accepted-document count is checked.
Upsert replaces an existing document with the same deterministic tenant-scoped ID.

Every write, search, and count uses the verified user's UUID as the namespace in
one shared index. Search uses an `embed` scoring clause on `chunk_text`; no raw
vector writes or vector queries are used. Counts use namespace statistics.
Writes, search visibility, and counts are eventually consistent: an immediate
search/count after indexing can lag. Existing data in other namespaces is not
moved or modified. Existing documents without `ragster_metadata` return empty
application metadata.

## Tests

```sh
uv sync
uv run pytest -q
```

Authentication tests mock Supabase HTTP responses and do not create real accounts or send confirmation emails.

For an **opt-in live test** using the configured providers:

```sh
uv run python -m scripts.smoke_documents
```

This creates two Supabase test users, exercises signup/login/refresh and document
index/search/count, checks cross-tenant isolation, and deletes only its own test
documents in `finally`, polling to verify deletion. It incurs Pinecone API costs
and requires email auto-confirm enabled (do not disable production confirmation
just to run it). Delete the printed test users from the Supabase dashboard afterward;
the configured anon key cannot delete users. Passwords and tokens are not printed.
