# 산업안전기사 3,000문항 + 범용 기사 CBT & SQLite 3

- **웹 CBT 바로 풀기 (GitHub Pages)**: https://mozoim.github.io/gisa/
- **구성**: 산업안전기사 필기 3,000문항 (2027 신 5과목 ↔ 구 6과목 실시간 전환) + SQLite 3 로컬 DB + SQL 스튜디오 + 전자문제집(TXT/CSV/JSON) 원클릭 임포트

## 주요 기능
- **2027 개편 신 5과목 (100문항 / 150분)** ↔ **구 6과목 (120문항 / 180분)** 모의고사 전환
- **과목별 과락(40점 미만) · 전체 평균(60점 이상)** 자동 판정
- **50:50 가로 분할 해설 UI** (정답/오답 선지별 해설 + 핵심 이론 박스 + 개인 메모)
- **전자문제집(TXT/CSV/JSON) 원클릭 임포트** 및 타 기사 자격증(`exam_name`) 확장 지원

## 로컬 PC에서 SQLite 3 DB 연동 실행하기
```bash
git clone https://github.com/mozoim/gisa.git
cd gisa
python3 gisa_cbt_server.py
```
- CBT 시험장: `http://127.0.0.1:8765/`
- SQL 스튜디오: `http://127.0.0.1:8765/sql`
