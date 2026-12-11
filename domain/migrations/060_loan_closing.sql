-- 闭馆时刻：白天/夜价格子以闭馆时刻为界，且借用区间按十分钟整格对齐。
ALTER TABLE loans_revisions ADD COLUMN closed_at INTEGER;
CREATE INDEX humidity_loan_grid ON humidity_samples(loan, loan_revision, observed_at);
