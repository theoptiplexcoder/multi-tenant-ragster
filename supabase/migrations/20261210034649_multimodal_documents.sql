-- Private document catalog and evidence manifest for the Ragster service.
-- The backend uses the service role only; browser roles receive no table access.

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.departments'::regclass
          AND conname = 'departments_id_enterprise_id_key'
    ) THEN
        ALTER TABLE public.departments
            ADD CONSTRAINT departments_id_enterprise_id_key UNIQUE (id, enterprise_id);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS public.documents (
    id uuid PRIMARY KEY,
    enterprise_id uuid NOT NULL,
    department_id uuid NOT NULL,
    title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    original_filename text NOT NULL CHECK (char_length(original_filename) BETWEEN 1 AND 200),
    storage_path text NOT NULL UNIQUE,
    mime_type text NOT NULL DEFAULT 'application/pdf' CHECK (mime_type = 'application/pdf'),
    byte_size bigint NOT NULL CHECK (byte_size BETWEEN 1 AND 5242880),
    page_count integer NOT NULL DEFAULT 0 CHECK (page_count >= 0),
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    status text NOT NULL CHECK (status IN ('processing', 'ready', 'needs_review', 'failed', 'deleting', 'deleted', 'delete_failed')),
    warnings jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(warnings) = 'array'),
    error_code text,
    created_by uuid NOT NULL,
    chunk_ids text[] NOT NULL DEFAULT ARRAY[]::text[],
    evidence_count integer NOT NULL DEFAULT 0 CHECK (evidence_count >= 0),
    pipeline_version text NOT NULL DEFAULT 'multimodal-v1',
    retired_storage_paths text[] NOT NULL DEFAULT ARRAY[]::text[],
    deleted_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT documents_id_enterprise_id_key UNIQUE (id, enterprise_id),
    CONSTRAINT documents_department_enterprise_fkey
        FOREIGN KEY (department_id, enterprise_id)
        REFERENCES public.departments (id, enterprise_id)
        ON DELETE RESTRICT
);

-- Older tenant deployments may already have `documents` with only its id
-- primary key. The evidence table uses a composite tenant-scoped reference.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.documents'::regclass
          AND conname = 'documents_id_enterprise_id_key'
    ) THEN
        ALTER TABLE public.documents
            ADD CONSTRAINT documents_id_enterprise_id_key UNIQUE (id, enterprise_id);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS documents_enterprise_department_created_idx
    ON public.documents (enterprise_id, department_id, created_at DESC);
CREATE INDEX IF NOT EXISTS documents_active_lookup_idx
    ON public.documents (enterprise_id, department_id, id, revision)
    WHERE deleted_at IS NULL AND status IN ('ready', 'needs_review');

CREATE TABLE IF NOT EXISTS public.document_evidence (
    enterprise_id uuid NOT NULL,
    department_id uuid NOT NULL,
    document_id uuid NOT NULL,
    document_revision integer NOT NULL CHECK (document_revision >= 1),
    evidence_id text NOT NULL CHECK (char_length(evidence_id) BETWEEN 1 AND 64),
    modality text NOT NULL CHECK (modality IN ('text', 'table', 'image')),
    page_number integer NOT NULL CHECK (page_number >= 1),
    content text,
    storage_path text,
    media_type text,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (enterprise_id, department_id, document_id, document_revision, evidence_id),
    FOREIGN KEY (department_id, enterprise_id)
        REFERENCES public.departments (id, enterprise_id) ON DELETE RESTRICT,
    FOREIGN KEY (document_id, enterprise_id)
        REFERENCES public.documents (id, enterprise_id) ON DELETE CASCADE,
    CHECK (content IS NULL AND storage_path IS NOT NULL AND
        ((modality = 'image' AND media_type LIKE 'image/%')
        OR (modality IN ('text', 'table') AND media_type = 'application/json')))
);

CREATE INDEX IF NOT EXISTS document_evidence_lookup_idx
    ON public.document_evidence (enterprise_id, department_id, document_id, document_revision, evidence_id);

ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_evidence ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.documents FROM anon, authenticated;
REVOKE ALL ON TABLE public.document_evidence FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.documents TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.document_evidence TO service_role;

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('tenant-pdfs', 'tenant-pdfs', false, 5242880, ARRAY['application/pdf'])
ON CONFLICT (id) DO UPDATE SET public = false, file_size_limit = 5242880,
    allowed_mime_types = ARRAY['application/pdf'];

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('tenant-evidence', 'tenant-evidence', false, 1048576,
        ARRAY['application/json', 'image/jpeg', 'image/png', 'image/tiff'])
ON CONFLICT (id) DO UPDATE SET public = false, file_size_limit = 1048576,
    allowed_mime_types = ARRAY['application/json', 'image/jpeg', 'image/png', 'image/tiff'];
