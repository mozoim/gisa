-- ============================================================================
-- 산업안전기사 3,000문항 + 범용 기사 자격증 CBT 마스터 데이터베이스 (SQLite 3)
-- 2027 신 5과목(100문항/150분) & 구 6과목(120문항/180분) 동시 지원
-- 라이선스: Public Domain (SQLite) — 완전 무료 · 무계정 · 표준 SQL 지원
-- ============================================================================

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- 1. 범용 기사 문제은행 마스터 테이블
CREATE TABLE IF NOT EXISTS questions (
    id              TEXT PRIMARY KEY,               -- 고유 문제 ID (예: SAF1-001 ~ SAF5-500, IMP-...)
    exam_name       TEXT NOT NULL DEFAULT '산업안전기사', -- 자격증/시험명 (범용 확장)
    subject         TEXT NOT NULL,                  -- 2027 개편 신 5과목명
    legacy_subject  TEXT NOT NULL DEFAULT '',       -- 구 6과목명
    type            TEXT NOT NULL DEFAULT '기출변형', -- 유형 (기출변형, 예상문제, 기출임포트)
    source          TEXT NOT NULL DEFAULT '',       -- 출처
    difficulty      TEXT NOT NULL DEFAULT '중',     -- 난이도 (하, 중, 상)
    unit            TEXT NOT NULL DEFAULT '일반',   -- 단원/세부주제
    stem            TEXT NOT NULL,                  -- 발문(문제 질문)
    passage         TEXT NOT NULL DEFAULT '',       -- 지문/보기/계산조건 박스
    choice_1        TEXT NOT NULL,                  -- ① 선지
    choice_2        TEXT NOT NULL,                  -- ② 선지
    choice_3        TEXT NOT NULL,                  -- ③ 선지
    choice_4        TEXT NOT NULL,                  -- ④ 선지
    answer          INTEGER NOT NULL CHECK (answer BETWEEN 1 AND 4), -- 정답 번호 (1~4)
    summary_exp     TEXT NOT NULL DEFAULT '',       -- 핵심 총평 해설
    exp_1           TEXT NOT NULL DEFAULT '',       -- ① 선지 해설
    exp_2           TEXT NOT NULL DEFAULT '',       -- ② 선지 해설
    exp_3           TEXT NOT NULL DEFAULT '',       -- ③ 선지 해설
    exp_4           TEXT NOT NULL DEFAULT '',       -- ④ 선지 해설
    theory_box      TEXT NOT NULL DEFAULT '',       -- 핵심 이론 요약 박스
    is_disabled     INTEGER NOT NULL DEFAULT 0 CHECK (is_disabled IN (0, 1)),
    memo            TEXT NOT NULL DEFAULT '',       -- 사용자 개인 암기 메모
    updated_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 2. 모의고사 회차 기록 테이블
CREATE TABLE IF NOT EXISTS exam_sessions (
    session_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_name           TEXT NOT NULL DEFAULT '산업안전기사',
    mode                TEXT NOT NULL DEFAULT '2027_5과목', -- '2027_5과목' | '구_6과목' | '과목별'
    title               TEXT NOT NULL DEFAULT '실전 모의고사',
    total_count         INTEGER NOT NULL DEFAULT 0,
    correct_count       INTEGER NOT NULL DEFAULT 0,
    score               REAL NOT NULL DEFAULT 0.0,
    passed              INTEGER NOT NULL DEFAULT 0 CHECK (passed IN (0, 1)), -- 1=합격, 0=불합격(평균미달 또는 과락)
    subject_scores_json TEXT NOT NULL DEFAULT '{}', -- 과목별 점수·과락 상세 JSON
    duration_sec        INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 3. 문항별 풀이 기록 (오답노트·정답률 집계용)
CREATE TABLE IF NOT EXISTS study_logs (
    log_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id     TEXT NOT NULL,
    session_id      INTEGER,
    selected_choice INTEGER NOT NULL CHECK (selected_choice BETWEEN 1 AND 4),
    is_correct      INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
    solved_at       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE,
    FOREIGN KEY (session_id) REFERENCES exam_sessions(session_id) ON DELETE SET NULL
);

-- 4. 자주 쓰는 SQL 즐겨찾기 테이블 (SQL 스튜디오 프리셋)
CREATE TABLE IF NOT EXISTS sql_saved_queries (
    query_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    title           TEXT NOT NULL,
    category        TEXT NOT NULL DEFAULT '조회',
    description     TEXT NOT NULL DEFAULT '',
    sql_text        TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 인덱스
CREATE INDEX IF NOT EXISTS idx_questions_exam_name  ON questions(exam_name);
CREATE INDEX IF NOT EXISTS idx_questions_subject    ON questions(subject);
CREATE INDEX IF NOT EXISTS idx_questions_legacy     ON questions(legacy_subject);
CREATE INDEX IF NOT EXISTS idx_questions_type       ON questions(type);
CREATE INDEX IF NOT EXISTS idx_questions_difficulty ON questions(difficulty);
CREATE INDEX IF NOT EXISTS idx_questions_disabled   ON questions(is_disabled);
CREATE INDEX IF NOT EXISTS idx_study_logs_qid       ON study_logs(question_id);
CREATE INDEX IF NOT EXISTS idx_study_logs_correct   ON study_logs(is_correct);

-- 과목별 현황 요약 뷰 (2027 5과목 & 구 6과목 기준)
CREATE VIEW IF NOT EXISTS v_subject_summary AS
SELECT
    exam_name AS 자격증,
    subject AS 신5과목,
    legacy_subject AS 구6과목,
    COUNT(*) AS 전체문항,
    SUM(CASE WHEN is_disabled = 0 THEN 1 ELSE 0 END) AS 활성문항,
    SUM(CASE WHEN type = '기출변형' THEN 1 ELSE 0 END) AS 기출변형,
    SUM(CASE WHEN type = '예상문제' THEN 1 ELSE 0 END) AS 예상문제,
    SUM(CASE WHEN type = '기출임포트' THEN 1 ELSE 0 END) AS 임포트문항,
    SUM(CASE WHEN difficulty = '상' THEN 1 ELSE 0 END) AS 난이도상
FROM questions
GROUP BY exam_name, subject, legacy_subject;

-- 자격증별 현황 요약 뷰
CREATE VIEW IF NOT EXISTS v_exam_summary AS
SELECT
    exam_name AS 자격증,
    COUNT(*) AS 전체문항,
    COUNT(DISTINCT subject) AS 과목수,
    SUM(CASE WHEN is_disabled = 0 THEN 1 ELSE 0 END) AS 활성문항
FROM questions
GROUP BY exam_name;
