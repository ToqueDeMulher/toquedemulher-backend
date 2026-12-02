-- Homepage carousel CMS. Same revision model as the announcement bar:
-- one private draft, one published revision, archived history.
CREATE TABLE IF NOT EXISTS public.banner_revision (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    status varchar(16) NOT NULL DEFAULT 'draft'
        CONSTRAINT ck_banner_revision_status
        CHECK (status IN ('draft', 'published', 'archived')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_banner_revision_live_status
    ON public.banner_revision (status)
    WHERE status IN ('draft', 'published');
CREATE INDEX IF NOT EXISTS ix_banner_revision_status ON public.banner_revision (status);

CREATE TABLE IF NOT EXISTS public.banner_asset (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    storage_path varchar(500) NOT NULL UNIQUE,
    public_url varchar(1000) NOT NULL UNIQUE,
    content_type varchar(40) NOT NULL
        CHECK (content_type IN ('image/jpeg', 'image/png', 'image/webp')),
    size_bytes integer NOT NULL CHECK (size_bytes > 0),
    width integer NOT NULL CHECK (width > 0),
    height integer NOT NULL CHECK (height > 0),
    variant varchar(16) NOT NULL CHECK (variant IN ('desktop', 'mobile')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.banner_slide (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    revision_id uuid NOT NULL REFERENCES public.banner_revision(id) ON DELETE CASCADE,
    banner_key uuid NOT NULL DEFAULT gen_random_uuid(),
    title varchar(80) NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 80),
    subtitle varchar(160),
    button_label varchar(40) NOT NULL CHECK (length(btrim(button_label)) BETWEEN 1 AND 40),
    destination varchar(500) NOT NULL
        CONSTRAINT ck_banner_slide_destination
        CHECK (
            length(destination) BETWEEN 1 AND 500
            AND destination LIKE '/%'
            AND destination NOT LIKE '//%'
            AND position(chr(92) IN destination) = 0
        ),
    alt_text varchar(200) NOT NULL CHECK (length(btrim(alt_text)) BETWEEN 1 AND 200),
    -- Slides only reference registered uploads; a referenced file cannot be removed.
    desktop_image_url varchar(1000) NOT NULL
        REFERENCES public.banner_asset(public_url) ON DELETE RESTRICT,
    mobile_image_url varchar(1000)
        REFERENCES public.banner_asset(public_url) ON DELETE RESTRICT,
    active boolean NOT NULL DEFAULT true,
    sort_order integer NOT NULL CONSTRAINT ck_banner_slide_sort_order CHECK (sort_order >= 1),
    CONSTRAINT uq_banner_slide_revision_order UNIQUE (revision_id, sort_order)
);

CREATE INDEX IF NOT EXISTS ix_banner_slide_revision_order
    ON public.banner_slide (revision_id, sort_order);
CREATE INDEX IF NOT EXISTS ix_banner_slide_banner_key ON public.banner_slide (banner_key);

-- Backend-only tables: FastAPI uses the database service connection and
-- Supabase Data API roles receive no direct policy.
ALTER TABLE public.banner_revision ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.banner_slide ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.banner_asset ENABLE ROW LEVEL SECURITY;
