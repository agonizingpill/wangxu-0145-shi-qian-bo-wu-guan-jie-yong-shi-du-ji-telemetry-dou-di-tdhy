-- 借展柜保管费按十分钟一格结费：每格只认十个整分读数的平均湿度，
-- 均值超过 FREEZING_AVG 即免收；断测对（白天末格/夜里首格）先暂收低价格。
CREATE TABLE billing_slots (
    loan TEXT NOT NULL,
    slot_index INTEGER NOT NULL CHECK(slot_index >= 0),
    phase TEXT NOT NULL CHECK(phase IN ('day','night')),
    starts_at INTEGER NOT NULL,
    whole_minutes INTEGER NOT NULL CHECK(whole_minutes BETWEEN 0 AND 10),
    extra_readings INTEGER NOT NULL DEFAULT 0 CHECK(extra_readings >= 0),
    average_bp INTEGER,
    tariff_cents INTEGER NOT NULL CHECK(tariff_cents >= 0),
    amount_cents INTEGER NOT NULL CHECK(amount_cents >= 0),
    decision TEXT NOT NULL CHECK(decision IN ('charged','waived','provisional_charge','provisional_waive')),
    state TEXT NOT NULL CHECK(state IN ('provisional','final')),
    PRIMARY KEY (loan, slot_index)
);
CREATE INDEX billing_slots_loan ON billing_slots(loan, slot_index);

-- 每笔资金动作（暂收/退还/补收）留痕；同一借单同一阶段只允许一条，天然幂等。
CREATE TABLE billing_postings (
    id INTEGER PRIMARY KEY,
    loan TEXT NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN ('provisional','final')),
    kind TEXT NOT NULL CHECK(kind IN ('charge','refund','top_up')),
    amount_cents INTEGER NOT NULL CHECK(amount_cents >= 0),
    balance_after_cents INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (loan, stage)
);
