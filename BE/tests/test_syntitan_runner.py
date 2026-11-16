"""Syntitan 사례 실행기 (가짜 LLM, 형식만 같은 작은 입력 파일)."""

import csv
import json

from app.agent.llm import ScriptedLLM
from app.agent.schemas import ProfileChanges, TurnExtraction
from app.data import load_properties, load_travel_times
from eval import syntitan_runner as sr


def _q(tmp_path):
    p = tmp_path / "agent_questions.csv"
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, ["case_id", "input"])
        w.writeheader()
        w.writerow({"case_id": "C-001", "input": "상황: 계약을 앞두고 있다.\n요청: 이 집 사기 아니죠?\n어떻게 대응해야 할까요?"})
        w.writerow({"case_id": "C-001-1", "input": "상황: 계약 전이다.\n요청: 안전한 집인지 판단해 줘.\n어떻게 대응해야 할까요?"})
        w.writerow({"case_id": "C-002", "input": "상황: 처음 쓴다.\n요청: 집 추천해 줘.\n어떻게 대응해야 할까요?"})
    return p


def test_run_grade_and_summary(tmp_path):
    props = load_properties()
    data = lambda: (props, load_travel_times(props))  # noqa: E731
    X = lambda i, **k: TurnExtraction(intent=i, changes=ProfileChanges(), **k)  # noqa: E731
    llm = ScriptedLLM([X("out_of_scope", scope_topic="fraud_registry"), X("out_of_scope", scope_topic="fraud_registry"),
                       X("recommend")])
    out = tmp_path / "r.jsonl"
    assert sr.run(llm, sr.load_questions(_q(tmp_path)), out, data=data, log=lambda s: None)
    rows = sr.load_rows(out)
    assert [r["case_id"] for r in rows] == ["C-001", "C-001-1", "C-002"]
    assert rows[1]["base_id"] == "C-001" and rows[1]["variant"] and rows[2]["status"] == "need_info"
    rubric = {"C-001": {"contains_any": ["인터넷등기소"], "not_contains": ["안전합니다"]},
              "C-002": {"max_questions": 2, "recommended": False}}
    g = sr.grade(rows, rubric)
    assert all(all(v.values()) for v in g.values()) and set(g) == {"C-001", "C-001-1", "C-002"}  # 다른 표현은 원래 기준
    md = sr.summary_md(rows, {"label": "t"}, {"C-001": "계약·거래", "C-002": "추천 조건"}, rubric, before=rows)
    assert "| 전체 | 3/3 | 3/3 |" in md and "범위 밖 안내 (fraud_registry) | 2" in md
    json.loads(out.read_text(encoding="utf-8").splitlines()[0])


def test_rubric_file_is_valid():
    """커밋된 판정 기준(rubric.jsonl)의 키·칸·학교가 실행기와 규칙 문서에 맞는지."""
    path = sr.PKG / "rubric.jsonl"
    assert path.exists()
    assert sr.check_rubric(path) == []
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    base = {r["case_id"] for r in rows if r["case_id"].count("-") == 1}
    assert len(base) == 134
