-- 台股 K 線訓練｜輪次資料庫安全增量遷移
-- 只新增新輪次資料，不刪除、不清空 public.decisions / practice_views。
-- 請在 Supabase Dashboard 的 SQL Editor 使用受信任管理者執行一次。
BEGIN;

CREATE TABLE IF NOT EXISTS public.training_rounds (
    reviewer TEXT NOT NULL,
    mode TEXT NOT NULL,
    round_no INTEGER NOT NULL,
    started_utc TEXT NOT NULL,
    pool_sha256 TEXT NOT NULL,
    PRIMARY KEY (reviewer, mode, round_no)
);

CREATE TABLE IF NOT EXISTS public.training_round_items (
    reviewer TEXT NOT NULL,
    mode TEXT NOT NULL,
    round_no INTEGER NOT NULL,
    position INTEGER NOT NULL,
    dataset_sha TEXT NOT NULL,
    chart_id TEXT NOT NULL,
    viewed_utc TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (reviewer, mode, round_no, position),
    UNIQUE (reviewer, mode, round_no, dataset_sha, chart_id),
    FOREIGN KEY (reviewer, mode, round_no)
        REFERENCES public.training_rounds(reviewer, mode, round_no)
);

CREATE INDEX IF NOT EXISTS training_rounds_items_lookup
  ON public.training_round_items(reviewer, mode, round_no);

-- 僅由 Streamlit 後端使用 PostgreSQL 私有連線；不授權匿名 Web API。
ALTER TABLE public.training_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.training_round_items ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
  public.training_rounds,
  public.training_round_items
FROM PUBLIC, anon, authenticated;

COMMIT;

-- 唯讀核對新資料表、舊版學習紀錄，以下查詢不修改資料。
SELECT
  (SELECT COUNT(*) FROM public.practice_views
     WHERE reviewer = 'local' AND mode = '第一階段｜成功組') AS old_stage1_views,
  (SELECT COUNT(*) FROM public.training_rounds
     WHERE reviewer = 'local' AND mode = '第一階段｜成功組') AS new_stage1_rounds,
  (SELECT COUNT(*) FROM public.training_round_items
     WHERE reviewer = 'local' AND mode = '第一階段｜成功組') AS new_stage1_round_items;

SELECT relname AS table_name, relrowsecurity AS rls_enabled
FROM pg_class
WHERE oid IN ('public.training_rounds'::regclass,
              'public.training_round_items'::regclass)
ORDER BY relname;
