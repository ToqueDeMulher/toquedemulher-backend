-- Archiving keeps a product (and every order, stock movement and image that
-- references it) while removing it from the admin's working list.
ALTER TABLE public.product
    ADD COLUMN IF NOT EXISTS archived_at timestamptz;

-- An archived product can never be live in the storefront.
UPDATE public.product SET active = false WHERE archived_at IS NOT NULL AND active;
ALTER TABLE public.product DROP CONSTRAINT IF EXISTS ck_product_archived_not_active;
ALTER TABLE public.product
    ADD CONSTRAINT ck_product_archived_not_active
    CHECK (archived_at IS NULL OR active = false);

CREATE INDEX IF NOT EXISTS ix_product_archived_at ON public.product (archived_at);
