ALTER TABLE public.category
    ADD COLUMN IF NOT EXISTS slug varchar(140),
    ADD COLUMN IF NOT EXISTS description varchar(2000),
    ADD COLUMN IF NOT EXISTS parent_id integer REFERENCES public.category(id) ON DELETE RESTRICT,
    ADD COLUMN IF NOT EXISTS image_url varchar(1000),
    ADD COLUMN IF NOT EXISTS sort_order integer NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    ADD COLUMN IF NOT EXISTS active boolean NOT NULL DEFAULT true,
    ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT timezone('UTC', now()),
    ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT timezone('UTC', now());

UPDATE public.category
SET slug = trim(both '-' from regexp_replace(
    lower(translate(name, 'ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüç',
                          'AAAAAEEEEIIIIOOOOOUUUUCaaaaaeeeeiiiiooooouuuuc')),
    '[^a-z0-9]+', '-', 'g'))
WHERE slug IS NULL;

ALTER TABLE public.category ALTER COLUMN slug SET NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_category_slug ON public.category (slug);
CREATE UNIQUE INDEX IF NOT EXISTS ux_category_name_ci ON public.category (lower(name));
CREATE INDEX IF NOT EXISTS ix_category_parent_id ON public.category(parent_id);
CREATE INDEX IF NOT EXISTS ix_category_active_order ON public.category(active, sort_order);

ALTER TABLE public.product
    ADD COLUMN IF NOT EXISTS primary_category_id integer REFERENCES public.category(id) ON DELETE RESTRICT;
UPDATE public.product p SET primary_category_id = link.category_id
FROM (SELECT product_id, min(category_id) category_id FROM public.categoryproductlink GROUP BY product_id) link
WHERE p.id = link.product_id AND p.primary_category_id IS NULL;
CREATE INDEX IF NOT EXISTS ix_product_primary_category_id ON public.product(primary_category_id);

ALTER TABLE public.category ENABLE ROW LEVEL SECURITY;
