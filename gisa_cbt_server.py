#!/usr/bin/env python3
"""
산업안전기사 3,000문항 + 범용 기사 자격증 CBT — 로컬 SQLite 3 중계 서버
- 실행: python3 gisa_cbt_server.py
- CBT 화면: http://127.0.0.1:8765/
- SQL 스튜디오: http://127.0.0.1:8765/sql
- 지원 기능: 2027 신 5과목 / 구 6과목 전환, 풀이/모의고사 DB 저장, 전자문제집(TXT/CSV/JSON) 원클릭 파싱·임포트
"""
import argparse
import csv
import io
import json
import re
import sqlite3
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent


def open_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _norm_stem(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _ans_to_int(val) -> int:
    s = str(val or "").strip()
    m_map = {"①": 1, "②": 2, "③": 3, "④": 4, "1": 1, "2": 2, "3": 3, "4": 4}
    if s in m_map:
        return m_map[s]
    for k, v in m_map.items():
        if k in s:
            return v
    return 1


def parse_comcbt_text(raw_text: str, default_exam: str = "임포트 자격증", default_subject: str = "1과목", default_legacy: str = "", default_source: str = "전자문제집 기출 임포트") -> list[dict]:
    """
    전자문제집(comcbt.com) 스타일 TXT, CSV, JSON을 자동 판별하여 표준 문항 리스트로 파싱한다.
    """
    text = raw_text.lstrip("\ufeff").strip()
    if not text:
        return []

    # 1. JSON 시도
    if text.startswith("[") or text.startswith("{"):
        try:
            obj = json.loads(text)
            arr = obj if isinstance(obj, list) else obj.get("questions", [])
            parsed = []
            for idx, q in enumerate(arr, 1):
                choices = q.get("choices") or [q.get("choice_1", ""), q.get("choice_2", ""), q.get("choice_3", ""), q.get("choice_4", "")]
                if len(choices) != 4 or not q.get("stem"):
                    continue
                ans_raw = q.get("answer", 0)
                # 0..3 or 1..4 판별
                ans_14 = int(ans_raw) + 1 if str(ans_raw) in ("0", "1", "2", "3") and "choiceExps" in q else _ans_to_int(ans_raw)
                if ans_14 < 1 or ans_14 > 4:
                    ans_14 = 1
                exps = q.get("choiceExps") or [q.get("exp_1", ""), q.get("exp_2", ""), q.get("exp_3", ""), q.get("exp_4", "")]
                if len(exps) != 4:
                    exps = [f"{'O' if i + 1 == ans_14 else 'X'}. 해설 미입력" for i in range(4)]
                parsed.append({
                    "id": str(q.get("id") or f"IMP-{uuid.uuid4().hex[:8].upper()}"),
                    "exam_name": str(q.get("exam_name") or default_exam),
                    "subject": str(q.get("subject") or default_subject),
                    "legacy_subject": str(q.get("legacy_subject") or default_legacy or q.get("subject") or default_subject),
                    "type": str(q.get("type") or "기출임포트"),
                    "source": str(q.get("source") or default_source),
                    "difficulty": str(q.get("difficulty") or "중"),
                    "unit": str(q.get("unit") or "기출임포트"),
                    "stem": str(q["stem"]).strip(),
                    "passage": str(q.get("passage") or ""),
                    "choices": [str(c).strip() for c in choices],
                    "answer": ans_14,
                    "summary_exp": str(q.get("summaryExp") or q.get("summary_exp") or ""),
                    "choiceExps": [str(e) for e in exps],
                    "theory_box": str(q.get("theoryBox") or q.get("theory_box") or ""),
                })
            if parsed:
                return parsed
        except Exception:
            pass

    # 2. CSV 시도 (헤더 포함 쉼표 구분)
    first_line = text.splitlines()[0]
    if "," in first_line and any(k in first_line for k in ("stem", "문제", "발문", "choice_1", "보기1")):
        try:
            reader = csv.DictReader(io.StringIO(text))
            parsed = []
            for row in reader:
                stem = (row.get("stem") or row.get("문제") or row.get("발문") or "").strip()
                c1 = (row.get("choice_1") or row.get("보기1") or row.get("선지1") or "").strip()
                c2 = (row.get("choice_2") or row.get("보기2") or row.get("선지2") or "").strip()
                c3 = (row.get("choice_3") or row.get("보기3") or row.get("선지3") or "").strip()
                c4 = (row.get("choice_4") or row.get("보기4") or row.get("선지4") or "").strip()
                if not stem or not all([c1, c2, c3, c4]):
                    continue
                ans_14 = _ans_to_int(row.get("answer") or row.get("정답") or "1")
                sum_exp = (row.get("summary_exp") or row.get("summaryExp") or row.get("해설") or "").strip()
                parsed.append({
                    "id": (row.get("id") or f"IMP-{uuid.uuid4().hex[:8].upper()}").strip(),
                    "exam_name": (row.get("exam_name") or row.get("자격증") or default_exam).strip(),
                    "subject": (row.get("subject") or row.get("과목") or default_subject).strip(),
                    "legacy_subject": (row.get("legacy_subject") or default_legacy or row.get("subject") or row.get("과목") or default_subject).strip(),
                    "type": (row.get("type") or "기출임포트").strip(),
                    "source": (row.get("source") or row.get("출처") or default_source).strip(),
                    "difficulty": (row.get("difficulty") or row.get("난이도") or "중").strip(),
                    "unit": (row.get("unit") or row.get("단원") or "기출임포트").strip(),
                    "stem": stem,
                    "passage": (row.get("passage") or row.get("보기") or "").strip(),
                    "choices": [c1, c2, c3, c4],
                    "answer": ans_14,
                    "summary_exp": sum_exp,
                    "choiceExps": [
                        (row.get(f"exp_{i}") or f"{'O' if i == ans_14 else 'X'}. {'정답 선지입니다.' if i == ans_14 else '오답 선지입니다.'}").strip()
                        for i in range(1, 5)
                    ],
                    "theory_box": (row.get("theory_box") or row.get("theoryBox") or "").strip(),
                })
            if parsed:
                return parsed
        except Exception:
            pass

    # 3. 전자문제집(comcbt.com) TXT 자동 파싱
    # 패턴: "1. 발문..." 또는 "1) 발문..." 뒤에 ① ② ③ ④ (또는 1) 2) 3) 4)), [정답] N, [해설] ...
    lines = text.splitlines()
    blocks = []
    cur_subject = default_subject
    cur_block = []

    subj_hdr_re = re.compile(r"^\s*(?:\[과목\]|제\s*\d+\s*과목\s*[:.]?)\s*(.+)$")
    q_start_re = re.compile(r"^\s*(\d{1,3})\s*[.)]\s+(.+)$")

    for line in lines:
        sm = subj_hdr_re.match(line)
        if sm and not re.search(r"[①②③④]", line):
            cur_subject = sm.group(1).strip()
            continue
        qm = q_start_re.match(line)
        if qm:
            # 선지 번호 "1) ..."가 아닌 문항 시작인지 확인 (선지가 이미 나오기 전이거나 이전 블록 종료)
            if cur_block:
                blocks.append((cur_subject, "\n".join(cur_block)))
            cur_block = [qm.group(2).strip()]
        else:
            if cur_block:
                cur_block.append(line.rstrip())
    if cur_block:
        blocks.append((cur_subject, "\n".join(cur_block)))

    parsed = []
    for subj, blk in blocks:
        # [정답] / 정답: / 답: 추출
        ans_14 = 1
        ans_m = re.search(r"(?:\[?정답\]?|정답|답)\s*[:：]?\s*([①②③④1-4])", blk)
        if ans_m:
            ans_14 = _ans_to_int(ans_m.group(1))
            blk_no_ans = blk[:ans_m.start()] + "\n" + blk[ans_m.end():]
        else:
            blk_no_ans = blk

        # [해설] / 해설: 추출
        exp_text = ""
        exp_m = re.search(r"(?:\[?해설\]?|해설)\s*[:：]?\s*(.+)$", blk_no_ans, re.DOTALL)
        if exp_m:
            exp_text = exp_m.group(1).strip()
            blk_body = blk_no_ans[:exp_m.start()].strip()
        else:
            blk_body = blk_no_ans.strip()

        # ① ② ③ ④ 선지 분리 (인라인 및 멀티라인 모두 지원)
        c_matches = list(re.finditer(r"(?:^|\s)([①②③④])\s*", blk_body))
        if len(c_matches) >= 4:
            # 마지막 4개 또는 첫 4개 사용
            c_matches = c_matches[:4]
            stem = blk_body[:c_matches[0].start()].strip()
            choices = []
            for idx, m in enumerate(c_matches):
                start = m.end()
                end = c_matches[idx + 1].start() if idx + 1 < len(c_matches) else len(blk_body)
                choices.append(re.sub(r"\s+", " ", blk_body[start:end]).strip())
        else:
            continue

        if not stem or any(not c for c in choices):
            continue

        parsed.append({
            "id": f"IMP-{uuid.uuid4().hex[:8].upper()}",
            "exam_name": default_exam,
            "subject": subj,
            "legacy_subject": default_legacy or subj,
            "type": "기출임포트",
            "source": default_source,
            "difficulty": "중",
            "unit": "전자문제집 임포트",
            "stem": re.sub(r"\n{3,}", "\n\n", stem),
            "passage": "",
            "choices": choices,
            "answer": ans_14,
            "summary_exp": exp_text or f"정답은 {ans_14}번입니다.",
            "choiceExps": [
                f"{'O' if i == ans_14 else 'X'}. {'정답 선지입니다.' if i == ans_14 else '오답 선지입니다.'}"
                for i in range(1, 5)
            ],
            "theory_box": "",
        })

    return parsed


def make_handler(db_path: Path, cbt_html_path: Path, studio_html_path: Path):
    class GisaCbtHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            print(f"[GISA-CBT] {self.address_string()} - {fmt % args}")

        def _send_json(self, payload: dict, status: int = 200):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, file_path: Path):
            if not file_path.exists():
                self.send_error(404, f"File not found: {file_path.name}")
                return
            body = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path

            if path in ("/", "/index.html", "/cbt"):
                self._send_html(cbt_html_path)
                return

            if path in ("/sql", "/sql/", "/studio"):
                self._send_html(studio_html_path)
                return

            if path == "/api/health":
                try:
                    with open_db(db_path) as conn:
                        total_q = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
                        active_q = conn.execute("SELECT COUNT(*) FROM questions WHERE is_disabled = 0").fetchone()[0]
                        logs_cnt = conn.execute("SELECT COUNT(*) FROM study_logs").fetchone()[0]
                        sess_cnt = conn.execute("SELECT COUNT(*) FROM exam_sessions").fetchone()[0]
                        exams = [r[0] for r in conn.execute("SELECT DISTINCT exam_name FROM questions ORDER BY exam_name").fetchall()]
                    self._send_json({
                        "ok": True,
                        "db_name": db_path.name,
                        "total_questions": total_q,
                        "active_questions": active_q,
                        "study_logs": logs_cnt,
                        "exam_sessions": sess_cnt,
                        "exams": exams,
                    })
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=500)
                return

            if path == "/api/questions":
                try:
                    with open_db(db_path) as conn:
                        rows = conn.execute("""
                            SELECT id, exam_name, subject, legacy_subject, type, source, difficulty, unit,
                                   stem, passage,
                                   choice_1, choice_2, choice_3, choice_4,
                                   answer, summary_exp,
                                   exp_1, exp_2, exp_3, exp_4,
                                   theory_box, is_disabled, memo
                            FROM questions
                            ORDER BY rowid ASC
                        """).fetchall()
                        # 최근 풀이 기록 맵
                        log_rows = conn.execute("""
                            SELECT question_id, selected_choice, is_correct
                            FROM study_logs
                            ORDER BY log_id ASC
                        """).fetchall()

                    questions = []
                    disabled_ids = {}
                    for r in rows:
                        q_obj = {
                            "id": r["id"],
                            "exam_name": r["exam_name"],
                            "subject": r["subject"],
                            "legacy_subject": r["legacy_subject"] or r["subject"],
                            "type": r["type"],
                            "source": r["source"],
                            "difficulty": r["difficulty"],
                            "unit": r["unit"],
                            "stem": r["stem"],
                            "passage": r["passage"] or "",
                            "choices": [r["choice_1"], r["choice_2"], r["choice_3"], r["choice_4"]],
                            "answer": int(r["answer"]) - 1,  # SQL 1..4 -> CBT 0..3
                            "summaryExp": r["summary_exp"],
                            "choiceExps": [r["exp_1"], r["exp_2"], r["exp_3"], r["exp_4"]],
                            "theoryBox": r["theory_box"] or "",
                            "memo": r["memo"] or "",
                        }
                        questions.append(q_obj)
                        if int(r["is_disabled"]) == 1:
                            disabled_ids[r["id"]] = True

                    wrong_ids = {}
                    solved_map = {}
                    for lr in log_rows:
                        qid = lr["question_id"]
                        solved_map[qid] = {"selected": int(lr["selected_choice"]) - 1, "correct": bool(lr["is_correct"])}
                        if int(lr["is_correct"]) == 0:
                            wrong_ids[qid] = True
                        elif qid in wrong_ids:
                            del wrong_ids[qid]

                    self._send_json({
                        "ok": True,
                        "total": len(questions),
                        "active": len(questions) - len(disabled_ids),
                        "disabledIds": disabled_ids,
                        "wrongIds": list(wrong_ids.keys()),
                        "solvedCount": len(solved_map),
                        "questions": questions,
                    })
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=500)
                return

            if path == "/api/schema":
                try:
                    with open_db(db_path) as conn:
                        objs = conn.execute("""
                            SELECT name, type
                            FROM sqlite_master
                            WHERE type IN ('table', 'view')
                              AND name NOT LIKE 'sqlite_%'
                            ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, name
                        """).fetchall()
                        result = []
                        for o in objs:
                            name = o["name"]
                            cols = conn.execute(f'PRAGMA table_info("{name}")').fetchall()
                            cnt = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                            result.append({
                                "name": name,
                                "type": o["type"],
                                "row_count": cnt,
                                "columns": [
                                    {"name": c["name"], "type": c["type"], "pk": bool(c["pk"])}
                                    for c in cols
                                ],
                            })
                    self._send_json({"ok": True, "objects": result})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=500)
                return

            if path == "/api/presets":
                try:
                    with open_db(db_path) as conn:
                        rows = conn.execute("""
                            SELECT query_id, title, category, description, sql_text, created_at
                            FROM sql_saved_queries
                            ORDER BY query_id ASC
                        """).fetchall()
                    self._send_json({"ok": True, "presets": [dict(r) for r in rows]})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=500)
                return

            if path == "/api/stats":
                try:
                    with open_db(db_path) as conn:
                        summary = [dict(r) for r in conn.execute("SELECT * FROM v_subject_summary").fetchall()]
                        sessions = [dict(r) for r in conn.execute(
                            "SELECT * FROM exam_sessions ORDER BY session_id DESC LIMIT 20"
                        ).fetchall()]
                    self._send_json({"ok": True, "summary": summary, "recent_sessions": sessions})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=500)
                return

            self.send_error(404, "Endpoint not found")

        def do_POST(self):
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/api/sql":
                t0 = time.perf_counter()
                try:
                    body = self._read_json_body()
                    sql = str(body.get("sql", "")).strip()
                    if not sql:
                        self._send_json({"ok": False, "error": "SQL 문장이 비어 있습니다.", "elapsed_ms": 0}, status=400)
                        return
                    with open_db(db_path) as conn:
                        cur = conn.execute(sql)
                        elapsed = round((time.perf_counter() - t0) * 1000, 2)
                        if cur.description is not None:
                            cols = [d[0] for d in cur.description]
                            rows = [list(r) for r in cur.fetchall()]
                            self._send_json({
                                "ok": True,
                                "mode": "query",
                                "columns": cols,
                                "rows": rows,
                                "rowcount": len(rows),
                                "elapsed_ms": elapsed,
                            })
                        else:
                            conn.commit()
                            self._send_json({
                                "ok": True,
                                "mode": "execute",
                                "rowcount": cur.rowcount,
                                "elapsed_ms": elapsed,
                            })
                except Exception as e:
                    elapsed = round((time.perf_counter() - t0) * 1000, 2)
                    self._send_json({"ok": False, "error": str(e), "elapsed_ms": elapsed}, status=200)
                return

            if path == "/api/import-text":
                try:
                    body = self._read_json_body()
                    raw_text = str(body.get("text", "")).strip()
                    exam_name = str(body.get("exam_name", "산업안전기사")).strip() or "산업안전기사"
                    subject = str(body.get("subject", "1과목")).strip() or "1과목"
                    legacy_subject = str(body.get("legacy_subject", "")).strip()
                    source = str(body.get("source", "전자문제집 기출 임포트")).strip() or "전자문제집 기출 임포트"
                    dry_run = bool(body.get("dry_run", False))

                    parsed = parse_comcbt_text(raw_text, exam_name, subject, legacy_subject, source)
                    if not parsed:
                        self._send_json({"ok": False, "error": "파싱된 문항이 없습니다. 번호(1. ...), 선지(①②③④) 형식을 확인해 주세요."}, status=400)
                        return

                    if dry_run:
                        self._send_json({"ok": True, "dry_run": True, "parsed_count": len(parsed), "preview": parsed[:5]})
                        return

                    with open_db(db_path) as conn:
                        existing_stems = {_norm_stem(r[0]) for r in conn.execute("SELECT stem FROM questions").fetchall()}
                        existing_ids = {r[0] for r in conn.execute("SELECT id FROM questions").fetchall()}

                        inserted = 0
                        skipped_dups = 0
                        to_insert = []
                        for q in parsed:
                            ns = _norm_stem(q["stem"])
                            if ns in existing_stems:
                                skipped_dups += 1
                                continue
                            qid = q["id"]
                            while qid in existing_ids:
                                qid = f"IMP-{uuid.uuid4().hex[:8].upper()}"
                            existing_ids.add(qid)
                            existing_stems.add(ns)
                            to_insert.append((
                                qid, q["exam_name"], q["subject"], q["legacy_subject"],
                                q["type"], q["source"], q["difficulty"], q["unit"],
                                q["stem"], q["passage"],
                                q["choices"][0], q["choices"][1], q["choices"][2], q["choices"][3],
                                q["answer"], q["summary_exp"],
                                q["choiceExps"][0], q["choiceExps"][1], q["choiceExps"][2], q["choiceExps"][3],
                                q["theory_box"]
                            ))
                            inserted += 1

                        if to_insert:
                            conn.executemany("""
                                INSERT INTO questions (
                                    id, exam_name, subject, legacy_subject, type, source, difficulty, unit,
                                    stem, passage, choice_1, choice_2, choice_3, choice_4, answer,
                                    summary_exp, exp_1, exp_2, exp_3, exp_4, theory_box
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, to_insert)
                            conn.commit()

                    self._send_json({
                        "ok": True,
                        "parsed_count": len(parsed),
                        "inserted": inserted,
                        "skipped_duplicates": skipped_dups,
                    })
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=500)
                return

            if path == "/api/study-log":
                try:
                    body = self._read_json_body()
                    qid = str(body.get("question_id", "")).strip()
                    sel = int(body.get("selected_choice", 0)) + 1  # 0..3 -> 1..4
                    is_corr = 1 if body.get("is_correct") else 0
                    sess_id = body.get("session_id")
                    with open_db(db_path) as conn:
                        conn.execute(
                            "INSERT INTO study_logs (question_id, session_id, selected_choice, is_correct) VALUES (?, ?, ?, ?)",
                            (qid, sess_id, sel, is_corr)
                        )
                        conn.commit()
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=400)
                return

            if path == "/api/exam-session":
                try:
                    body = self._read_json_body()
                    with open_db(db_path) as conn:
                        cur = conn.execute("""
                            INSERT INTO exam_sessions (exam_name, mode, title, total_count, correct_count, score, passed, subject_scores_json, duration_sec)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            str(body.get("exam_name", "산업안전기사")),
                            str(body.get("mode", "2027_5과목")),
                            str(body.get("title", "실전 모의고사")),
                            int(body.get("total_count", 0)),
                            int(body.get("correct_count", 0)),
                            float(body.get("score", 0.0)),
                            1 if body.get("passed") else 0,
                            json.dumps(body.get("subject_scores", {}), ensure_ascii=False),
                            int(body.get("duration_sec", 0)),
                        ))
                        conn.commit()
                        sid = cur.lastrowid
                    self._send_json({"ok": True, "session_id": sid})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=400)
                return

            if path == "/api/reset-logs":
                try:
                    with open_db(db_path) as conn:
                        conn.execute("DELETE FROM study_logs;")
                        conn.execute("DELETE FROM exam_sessions;")
                        conn.commit()
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=500)
                return

            if path == "/api/toggle-disable":
                try:
                    body = self._read_json_body()
                    qid = str(body.get("question_id", "")).strip()
                    is_dis = 1 if body.get("is_disabled") else 0
                    with open_db(db_path) as conn:
                        conn.execute("UPDATE questions SET is_disabled = ?, updated_at = datetime('now','localtime') WHERE id = ?", (is_dis, qid))
                        conn.commit()
                    self._send_json({"ok": True, "question_id": qid, "is_disabled": is_dis})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=400)
                return

            if path == "/api/memo":
                try:
                    body = self._read_json_body()
                    qid = str(body.get("question_id", "")).strip()
                    memo = str(body.get("memo", ""))
                    with open_db(db_path) as conn:
                        conn.execute("UPDATE questions SET memo = ?, updated_at = datetime('now','localtime') WHERE id = ?", (memo, qid))
                        conn.commit()
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=400)
                return

            if path == "/api/presets":
                try:
                    body = self._read_json_body()
                    title = str(body.get("title", "")).strip()
                    category = str(body.get("category", "조회")).strip() or "조회"
                    description = str(body.get("description", "")).strip()
                    sql_text = str(body.get("sql_text", "")).strip()
                    if not title or not sql_text:
                        self._send_json({"ok": False, "error": "제목과 SQL 내용을 입력해 주세요."}, status=400)
                        return
                    with open_db(db_path) as conn:
                        cur = conn.execute(
                            "INSERT INTO sql_saved_queries (title, category, description, sql_text) VALUES (?, ?, ?, ?)",
                            (title, category, description, sql_text)
                        )
                        conn.commit()
                    self._send_json({"ok": True, "query_id": cur.lastrowid})
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, status=500)
                return

            self.send_error(404, "Endpoint not found")


    return GisaCbtHandler


def main():
    parser = argparse.ArgumentParser(description="산업안전기사 3,000문항 + 범용 기사 CBT SQLite 서버")
    parser.add_argument("--db", default=str(BASE_DIR / "gisa_safety_3000.db"), help="SQLite DB 경로")
    parser.add_argument("--cbt", default=str(BASE_DIR / "index.html"), help="CBT HTML 경로")
    parser.add_argument("--studio", default=str(BASE_DIR / "sql_studio.html"), help="SQL Studio HTML 경로")
    parser.add_argument("--port", type=int, default=8765, help="포트 번호 (기본 8765)")
    parser.add_argument("--no-browser", action="store_true", help="브라우저 자동 열기 비활성화")
    args = parser.parse_args()

    db_path = Path(args.db)
    cbt_path = Path(args.cbt)
    studio_path = Path(args.studio)

    if not db_path.exists():
        raise FileNotFoundError(f"DB 파일을 찾을 수 없습니다: {db_path}")

    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(db_path, cbt_path, studio_path))
    url = f"http://127.0.0.1:{args.port}/"
    print("=" * 64)
    print(f" 산업안전기사 3,000문항 + 범용 기사 CBT 서버가 실행되었습니다!")
    print(f" - CBT 시험장: {url}")
    print(f" - SQL 스튜디오: {url}sql")
    print(f" - DB 파일: {db_path}")
    print(" 종료하려면 Ctrl+C를 누르세요.")
    print("=" * 64)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 안전하게 종료합니다.")
        server.server_close()


if __name__ == "__main__":
    main()
