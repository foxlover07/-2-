# Syntitan Ready for Agent 사례 패키지

CUBIG Syntitan 이 챗봇 규칙 문서(v1.1)로 만든 사례 134건, 입력 166건(같은 문제를 다르게 표현한 32건 포함).
발표·보고서의 "성능 개선" 근거로 쓴다. 우리 평가 케이스(`eval/cases/`)와 달리 **외부에서 만든 평가 세트**다.

## 파일 (원본은 커밋하지 않음)

| 파일 | 내용 | 커밋 |
|---|---|---|
| `agent_questions.csv` | 챗봇에 보낼 입력 166건 | ✗ (패키지 원본) |
| `cases.csv` | 사례 134건: 분류, 상황, 통상 문의와 다른 점, 관련 문서 구절 | ✗ |
| `사용자_매뉴얼.md` | 패키지 사용법 | ✗ |
| `rubric.jsonl` | 우리가 정한 대응 = 판정 기준 (2단계에서 만든다) | ✓ |

## 순서 (패키지 매뉴얼)

1. **보완 전 확인** — 입력을 그대로, 하나씩 새 대화로 보낸다 (프로필 없음).
   `uv run python scripts/eval_syntitan.py --label 보완전`
2. **검토·보강** — `cases.csv` 를 보고 대응을 정해 `rubric.jsonl` 에 적는다. 그 대응이 나오도록 **자료(`docs/chatbot-rules.md`)만** 고친다.
3. **보완 후 확인** — 같은 방식으로 다시 보내고 비교한다.
   `uv run python scripts/eval_syntitan.py --label 보완후`
   `uv run python scripts/eval_syntitan.py --summary eval/results/<보완후>.jsonl --before eval/results/<보완전>.jsonl`

## 지킬 것

- 챗봇에는 `agent_questions.csv` 의 입력만 보낸다. `cases.csv` 의 상황·관련 문서를 규칙 문서에 그대로 붙이지 않는다
  (붙이면 시험 문제를 자료에 넣는 것이라 비교를 믿을 수 없다). 규칙 문서는 일반 규칙으로 고친다.
- 1과 3 사이에는 규칙 문서만 바꾼다. 모델, 프롬프트 틀(`app/agent/llm.py`), 코드(도구·검증)는 그대로 둔다.
  코드를 고쳐야 하는 문제는 따로 적어 두고, 보완 후 확인이 끝난 뒤 고친다.
- 판정 기준(`rubric.jsonl`)은 보완 전 답을 보기 전에 정하는 것이 좋다. 정한 뒤에는 1과 3에 같은 기준을 쓴다.
- 결과 jsonl 에는 답 원문(매물 주소)이 들어가 커밋하지 않는다. 요약 표(md)만 커밋한다.

## rubric.jsonl 형식

한 줄 = `{"case_id": "C-001", "rules": ["R-309"], "expect": {...}, "note": "정한 대응"}`.
`expect` 키는 대화 판정과 같다 (`eval/README.md` 의 L4 표): `intent`, `contains_any`, `not_contains`, `asks_for_any`,
`max_questions`, `recommended`, `exclusions_count`, `numbers_grounded` 등. 다른 표현(`C-001-1`)은 원래 사례(`C-001`)의 기준을 쓴다.
