# Tenant workspace UI implementation plan

Updated: 2026-12-09. Scope: implement a Vite + DaisyUI frontend for tenant admins and tenant members, backed by the existing authenticated FastAPI/Supabase/Pinecone services. Implementation follows the recommended defaults; applying the database migration and live provider verification remain deployment steps.

## Product outcome

Build one responsive tenant workspace with role-aware navigation:

- **Tenant admins** manage departments, upload and manage department PDFs, invite users by email, and set each member's department access.
- **Members** see only departments they are granted, can ask the existing RAG chatbot questions over those departments, and can browse/search the documents they can access.
- Every API call derives tenant, user, and department authorization from the verified session. The browser never selects a tenant or grants itself access.

## Current repository findings

- `web/` now contains a Vite React TypeScript app with DaisyUI, session-aware routes, admin overview, chat, department library, PDF lifecycle UI, and member-access UI.
- FastAPI serves `web/dist` when built; local development proxies `/api` through Vite and preserves the existing HttpOnly cookie session.
- Enterprise APIs now include department rename/delete and email-only invites. Department deletion is blocked while grants or document records exist. Member permissions remain department grants; role changes and member removal are outside this release.
- PDF routes use an authoritative Postgres catalog and private Supabase Storage bucket, track revisions and Pinecone chunk IDs, and support upload/list/download/rename/replace/soft-delete/restore/retry. Retrieval excludes non-active catalog documents.
- Apply `supabase/migrations/20261209073844_tenant_documents_catalog.sql` to the target Supabase project before using document catalog endpoints.
- The authenticated `/api/v1/chat` route is used by the chat screen; provider keys stay server-side.

## Interface direction

Use a calm, compact enterprise dashboard: light neutral canvas, dark teal navigation, white bordered cards, clear status badges, and one strong primary action per page. DaisyUI components should provide consistent buttons, forms, tables, alerts, tabs, dropdowns, modal confirmations, and responsive drawer navigation. Keep forms inline for common actions and use dialogs only for destructive confirmation or focused editing.

### Shared shell

- Left sidebar on desktop; DaisyUI drawer on narrow screens.
- Tenant name and current user in the header; profile menu contains sign out.
- Navigation: **Chat**, **Departments**, **Documents**; admins additionally see **People & access**.
- Show the current page title, a short description, and primary action in the content header.
- Use a global toast/alert region for API success and error feedback. Show loading skeletons, empty states, and retry actions instead of blank panels.
- Route guard loads `/api/v1/auth/me`; unauthenticated users go to login. Hide admin navigation for members, but treat server-side 403 responses as authoritative.

### Member experience

1. **Chat home:** conversational layout with message history, composer, send/stop states, and source chips/cards below each answer. Render source title, department and page when available. Link to the department document detail when supported. Provide a first-use prompt and a helpful no-access empty state.
2. **Department page:** department header, document count, document list, and search. Show only departments returned by the current user's authorized `/enterprise/departments` response.
3. **No assigned departments:** explain that an administrator needs to grant access; do not show other tenant departments or a generic tenant-wide search.

### Tenant admin experience

1. **Admin overview:** summary cards for department count, member count, and document counts; quick actions for adding a department, uploading a PDF, and inviting a member. Counts are conveniences, not authorization inputs.
2. **Departments:** searchable list/table with department name, slug, document count, and actions. Create and rename through a dialog; deletion is available only after the backend defines safe behavior for documents and grants. Department details open that department's document library.
3. **Department document library:** upload drop zone with PDF validation and progress; table with name, size, page count, ingestion state, uploaded date, and actions. Actions: preview/download, edit display name, replace/reprocess PDF, and delete. Include status states such as Processing, Ready, Needs review, and Failed, plus retry/review details. Clearly show that deleting a PDF also removes its indexed chunks.
4. **People & access:** table with email, role, invitation/membership state, department grants, and last activity if available. Invite form requires only email; an optional department multi-select may grant initial access. Each member row opens an access editor with explicit department checkboxes and Save/Cancel. Display admins as organization-wide access, and protect the last-admin case from lockout once role changes/removal exist.

## Implementation phases

### Phase 1 — Frontend foundation and session-aware shell

- Create the Vite application under `web/`; confirm whether the project uses React or another Vite framework before selecting UI packages. Configure DaisyUI with the chosen Tailwind version and establish tokens, typography, responsive breakpoints, and accessible focus states.
- Add typed API client, environment configuration for the backend origin, route layout, session/profile loading, role-aware navigation, and standardized error handling.
- Continue using the existing HttpOnly `ragster_session` cookie for same-origin browser requests. If frontend and API are deployed on separate origins, document and configure credentialed CORS and cookie settings before deployment; never put service-role or model keys in Vite variables.
- During migration, either serve the Vite build from FastAPI or configure a same-origin reverse proxy. Replace `/login`, `/app`, and `/admin` static page links only when the new routes are deployable.

**Acceptance:** signed-out visitors reach login; admins and members see the correct navigation; refresh retains session; 401 returns to login; a member cannot open an admin route by typing its URL.

**Status:** IMPLEMENTED. Frontend TypeScript and production build have succeeded. Backend serves the build when `web/dist` exists.

### Phase 2 — Departments and member permissions

- Implement department list/create/rename screens with the existing enterprise API. Add backend `PATCH`/`PUT` department rename and a deliberate delete policy before exposing those actions.
- Change `MemberInvite.department_ids` to allow an empty list. Keep `email` required and validate every provided department belongs to the authenticated tenant. Continue creating the auth invite and enterprise membership server-side.
- Add invite outcome states: invite sent, already invited/already a member, invalid email, and provider unavailable. Avoid exposing whether an unrelated account exists.
- Implement member list and department grant editing using the existing endpoints. Add explicit empty-access state and guard against accidental removal of all grants with a confirmation and explanation.
- Decide whether “permissions” means department access only or includes promoting members to admins/removing them. Recommended initial release: department grants only; admin role changes and member removal need audited backend endpoints and last-admin safeguards.

**Acceptance:** entering only an email sends an invite; the member is attached to this tenant; an admin can later grant/revoke department access; a member cannot list or access ungranted departments; all cross-tenant identifiers are rejected by the backend.

**Status:** IMPLEMENTED. Department selection on invite is optional; authorization remains server-side.

### Phase 3 — Document catalog and PDF lifecycle APIs

- Add an authoritative `documents` table keyed by document UUID with `enterprise_id`, `department_id`, display filename, storage object key, MIME type, byte size, page count, ingestion status, timestamps, and safe error/review details. Add foreign keys and tenant/department consistency constraints. Use Supabase Storage for original PDFs; do not store PDF bytes in Postgres rows or browser local storage.
- Ensure vector chunks contain the authoritative `document_id`; keep a stable mapping from document ID to all Pinecone chunk IDs. Do not rely on caller-supplied Pinecone metadata as the ACL or source of truth.
- Extend ingestion to create/update the catalog row, store the original PDF, index chunks, and mark status. Reconcile failure paths so a partially uploaded/indexed document cannot appear Ready. Current ingestion is synchronous; if processing time becomes user-visible, add a bounded job/status API before adding queue-heavy UI.
- Add authenticated routes: list/filter documents by authorized department, document metadata/detail, signed download or streamed download, rename metadata, replace/reprocess file, and delete. Admin-only document mutations; member read/download/search only within granted departments (unless policy later allows member uploads).
- Implement deletion as a coordinated lifecycle: mark deleting, delete every Pinecone chunk in the derived enterprise/department namespace, delete the Storage object, then remove/archive the catalog record. Make retries idempotent and surface partial deletion for admin repair. Never let request JSON select tenant, namespace, or a Storage bucket.
- Add backend department deletion only after defining whether it is blocked while documents/members exist or cascades through the full storage/index lifecycle. Prefer blocking with a clear reason until explicit cleanup is implemented.

**Acceptance:** list/upload/view/rename/replace/delete works per department; only authorized users can read; only tenant admins can mutate; deleting/replacing a PDF leaves no stale chunks; document states remain truthful when provider work fails.

**Status:** IMPLEMENTED IN CODE. Migration application and live Supabase Storage/Pinecone lifecycle checks remain deployment steps.

### Phase 4 — Customer RAG chat and source UX

- Build the chat page on `POST /api/v1/chat`; send conversation context only as needed and keep it bounded. Show pending/error/retry states and preserve the current conversation in UI state or an explicitly designed persistence API.
- Display source citations returned by the server; map `[S1]` references to source cards and avoid fabricating a link when document metadata is unavailable.
- Show a no-evidence answer as a normal, honest response. Distinguish that from retrieval/provider failure, which should show a retryable error.

**Acceptance:** answer content, source labels and source cards line up; users cannot request arbitrary tenant/dept IDs; failures are visible and recoverable without leaking provider secrets.

**Status:** IMPLEMENTED. The chat UI calls the authenticated endpoint and links citations to the source department.

### Phase 5 — Accessibility, security review, and release

- Check keyboard navigation, focus handling in DaisyUI dialogs/drawers, labels, contrast, responsive tables, and screen-reader status announcements.
- Verify upload file type/size feedback in the UI while retaining authoritative server validation. Sanitize filenames for display and render document text as text, never injected HTML.
- Validate tenant isolation and role checks at API boundaries, session-cookie behavior, invite replay/duplicate handling, storage object access, and Pinecone cleanup. Add automated frontend/API tests as part of implementation.
- Build and deploy the Vite assets behind the authenticated API origin; remove or redirect legacy static admin/workspace pages after parity is confirmed.

## API work inventory

| Capability | Current state | Required work |
| --- | --- | --- |
| Login/session/profile | Supabase Auth, HttpOnly session, `/auth/me` exist | Frontend integration and deployment origin setup |
| Department listing/create | Existing admin/member list and admin create | Rename endpoint; safe delete policy and endpoint |
| Email-only invite | Existing invite, but requires a nonempty department list | Make department grants optional; return invitation/membership state robustly |
| Department permissions | Existing list and replace-grants endpoints | UI integration; optional role/removal APIs only if required |
| PDF upload/ingest | Synchronous extraction and Pinecone indexing; accepts several formats | PDF-only UI; catalog, Storage originals, status, update/delete/download APIs |
| PDF list/detail/CRUD | No authoritative catalog or CRUD routes | Supabase migration, Storage policy, document service/routes, Pinecone delete |
| RAG chat | Authenticated chat route returns answer and source metadata | Frontend chat and citation rendering |

## Decisions applied

Applied defaults: admins own document CRUD; members have chat/search/read access only; permissions are department grants; deletion is recoverable soft delete. No retention purge job is configured yet.
