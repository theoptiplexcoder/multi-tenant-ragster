-- Tenant and department membership schema used by the FastAPI service.
-- This migration uses invoker-rights RPCs; the backend calls them with its
-- server-only service role key.

CREATE TABLE IF NOT EXISTS public.enterprises (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL CHECK (char_length(name) BETWEEN 2 AND 160),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.enterprise_members (
    user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    email text NOT NULL,
    enterprise_id uuid NOT NULL REFERENCES public.enterprises(id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('admin', 'member')),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT enterprise_members_user_enterprise_key UNIQUE (user_id, enterprise_id)
);

CREATE TABLE IF NOT EXISTS public.departments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    enterprise_id uuid NOT NULL REFERENCES public.enterprises(id) ON DELETE CASCADE,
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 100),
    slug text NOT NULL CHECK (slug ~ '^[a-z0-9][a-z0-9-]{0,62}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT departments_enterprise_slug_key UNIQUE (enterprise_id, slug),
    CONSTRAINT departments_id_enterprise_id_key UNIQUE (id, enterprise_id)
);

CREATE TABLE IF NOT EXISTS public.department_members (
    user_id uuid NOT NULL,
    enterprise_id uuid NOT NULL,
    department_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, department_id),
    FOREIGN KEY (user_id, enterprise_id)
        REFERENCES public.enterprise_members(user_id, enterprise_id) ON DELETE CASCADE,
    FOREIGN KEY (department_id, enterprise_id)
        REFERENCES public.departments(id, enterprise_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS enterprise_members_enterprise_idx
    ON public.enterprise_members (enterprise_id, created_at);
CREATE INDEX IF NOT EXISTS department_members_enterprise_user_idx
    ON public.department_members (enterprise_id, user_id);

ALTER TABLE public.enterprises ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.enterprise_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.departments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.department_members ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.enterprises, public.enterprise_members,
    public.departments, public.department_members FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.enterprises,
    public.enterprise_members, public.departments, public.department_members TO service_role;

CREATE OR REPLACE FUNCTION public.bootstrap_enterprise(
    p_owner_user_id uuid, p_name text, p_email text
) RETURNS uuid
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    new_enterprise_id uuid;
BEGIN
    INSERT INTO public.enterprises(name) VALUES (p_name)
    RETURNING id INTO new_enterprise_id;
    INSERT INTO public.enterprise_members(user_id, email, enterprise_id, role)
    VALUES (p_owner_user_id, lower(p_email), new_enterprise_id, 'admin');
    RETURN new_enterprise_id;
END;
$$;

CREATE OR REPLACE FUNCTION public.add_enterprise_member(
    p_user_id uuid, p_email text, p_enterprise_id uuid, p_department_ids uuid[]
) RETURNS void
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.enterprises WHERE id = p_enterprise_id) THEN
        RAISE EXCEPTION 'enterprise not found';
    END IF;
    IF EXISTS (
        SELECT 1 FROM unnest(coalesce(p_department_ids, ARRAY[]::uuid[])) requested(id)
        LEFT JOIN public.departments d ON d.id = requested.id AND d.enterprise_id = p_enterprise_id
        WHERE d.id IS NULL
    ) THEN
        RAISE EXCEPTION 'department does not belong to enterprise';
    END IF;
    INSERT INTO public.enterprise_members(user_id, email, enterprise_id, role)
    VALUES (p_user_id, lower(p_email), p_enterprise_id, 'member');
    INSERT INTO public.department_members(user_id, enterprise_id, department_id)
    SELECT p_user_id, p_enterprise_id, requested.id
    FROM unnest(coalesce(p_department_ids, ARRAY[]::uuid[])) requested(id);
END;
$$;

CREATE OR REPLACE FUNCTION public.set_member_departments(
    p_user_id uuid, p_enterprise_id uuid, p_department_ids uuid[]
) RETURNS void
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM public.enterprise_members
        WHERE user_id = p_user_id AND enterprise_id = p_enterprise_id AND role = 'member'
    ) THEN
        RAISE EXCEPTION 'enterprise member not found';
    END IF;
    IF EXISTS (
        SELECT 1 FROM unnest(coalesce(p_department_ids, ARRAY[]::uuid[])) requested(id)
        LEFT JOIN public.departments d ON d.id = requested.id AND d.enterprise_id = p_enterprise_id
        WHERE d.id IS NULL
    ) THEN
        RAISE EXCEPTION 'department does not belong to enterprise';
    END IF;
    DELETE FROM public.department_members
    WHERE user_id = p_user_id AND enterprise_id = p_enterprise_id;
    INSERT INTO public.department_members(user_id, enterprise_id, department_id)
    SELECT p_user_id, p_enterprise_id, requested.id
    FROM unnest(coalesce(p_department_ids, ARRAY[]::uuid[])) requested(id);
END;
$$;

REVOKE ALL ON FUNCTION public.bootstrap_enterprise(uuid, text, text) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.add_enterprise_member(uuid, text, uuid, uuid[]) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.set_member_departments(uuid, uuid, uuid[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.bootstrap_enterprise(uuid, text, text) TO service_role;
GRANT EXECUTE ON FUNCTION public.add_enterprise_member(uuid, text, uuid, uuid[]) TO service_role;
GRANT EXECUTE ON FUNCTION public.set_member_departments(uuid, uuid, uuid[]) TO service_role;
