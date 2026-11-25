# myRag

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

## Tests

```sh
uv sync
uv run pytest -q
```

Authentication tests mock Supabase HTTP responses and do not create real accounts or send confirmation emails.
