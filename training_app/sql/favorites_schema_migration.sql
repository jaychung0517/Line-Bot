-- 台股 K 線決策訓練｜第一階段成功組「我的最愛」一次性安全遷移
-- Supabase SQL Editor：以既有資料庫管理者執行一次。
-- 不修改、不刪除任何 training_rounds/round_items/practice_views/decisions。
BEGIN;

CREATE TABLE IF NOT EXISTS public.training_favorites (
    reviewer TEXT NOT NULL,
    dataset_sha TEXT NOT NULL,
    chart_id TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    marked_utc TEXT NOT NULL,
    PRIMARY KEY (reviewer, dataset_sha, chart_id)
);

-- Only Streamlit's private server-side PostgreSQL role may access this table.
-- No public/anon/authenticated PostgREST endpoint is granted.
ALTER TABLE public.training_favorites ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.training_favorites FROM PUBLIC, anon, authenticated;

COMMIT;

-- Read-only verification
SELECT COUNT(*) AS favorites_count
FROM public.training_favorites;
SELECT relname AS table_name, relrowsecurity AS rls_enabled
FROM pg_class WHERE oid='public.training_favorites'::regclass;
