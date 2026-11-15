"""Syntitan 사례 패키지 실행 (실제 LLM). BE 폴더에서:

    # 패키지(zip)를 BE/eval/syntitan/ 에 풀어 둔다: agent_questions.csv, cases.csv, 사용자_매뉴얼.md
    uv run python scripts/eval_syntitan.py --label 보완전                    # 1. 보완 전 (입력 166건, 약 200회 호출)
    uv run python scripts/eval_syntitan.py --label 보완전 --limit 5          # 먼저 5건만 시험
    uv run python scripts/eval_syntitan.py --resume eval/results/<파일>.jsonl  # 한도에 걸려 멈춘 곳부터
    uv run python scripts/eval_syntitan.py --summary eval/results/<보완후>.jsonl --before eval/results/<보완전>.jsonl
                                                                             # 3. 판정 기준(rubric.jsonl)으로 전후 표

- 입력은 agent_questions.csv 의 문장을 그대로, 입력마다 새 대화로 보낸다 (프로필 없음). 매뉴얼의 방식이다.
- 1과 3 사이에는 규칙 문서(docs/chatbot-rules.md)만 바꾼다. 결과표에 규칙 문서 버전·커밋이 남는다.
- 결과: eval/results/<시각>_syntitan_<이름>.jsonl (답 원문, 커밋 안 함) + .md (요약 표).
- Gemini 하루 한도(약 500회 가정)를 생각해 우리 평가(scripts/eval_agent.py)와 같은 날 돌릴 때는 호출 수를 확인한다.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BE_DIR))

from app.agent import rules  # noqa: E402
from app.agent.llm import LLMUnavailable, gemini_from_env  # noqa: E402
from app.data import load_properties, load_travel_times  # noqa: E402
from eval.runner import Paced  # noqa: E402
from eval.syntitan_runner import PKG, load_categories, load_questions, load_rows, load_rubric, run, summary_md  # noqa: E402

RESULTS = BE_DIR / "eval" / "results"


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=BE_DIR, capture_output=True, text=True,
                              timeout=5).stdout.strip() or "?"
    except Exception:  # noqa: BLE001
        return "?"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="run")
    ap.add_argument("--questions", default=str(PKG / "agent_questions.csv"))
    ap.add_argument("--cases", default=str(PKG / "cases.csv"), help="분류를 요약 표에 쓰는 데만 쓴다 (챗봇에는 주지 않음)")
    ap.add_argument("--rubric", default=str(PKG / "rubric.jsonl"))
    ap.add_argument("--ids", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--rpm", type=float, default=12)
    ap.add_argument("--resume", default="")
    ap.add_argument("--summary", default="")
    ap.add_argument("--before", default="")
    a = ap.parse_args()

    cats = load_categories(Path(a.cases))
    rubric = load_rubric(Path(a.rubric))
    before = load_rows(Path(a.before)) if a.before else None
    if a.summary:
        path = Path(a.summary)
        md = summary_md(load_rows(path), {"label": path.stem}, cats, rubric, before)
        path.with_suffix(".md").write_text(md, encoding="utf-8")
        print(md)
        return 0

    qpath = Path(a.questions)
    if not qpath.exists():
        print(f"입력 파일이 없습니다: {qpath} (Syntitan 패키지를 BE/eval/syntitan/ 에 풀어 주세요)")
        return 1
    qs = load_questions(qpath)
    if a.ids:
        want = set(a.ids.split(","))
        qs = [q for q in qs if q["case_id"] in want]
    if a.limit:
        qs = qs[: a.limit]
    try:
        base = gemini_from_env()
    except LLMUnavailable as e:
        print(f"LLM 설정이 없어 실행하지 않습니다: {e}")
        return 1
    llm = Paced(base, a.rpm)
    props = load_properties()
    travel = load_travel_times(props)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.resume:
        out = Path(a.resume)
        done = {r["case_id"] for r in load_rows(out) if not r.get("error")}
    else:
        out = RESULTS / f"{datetime.now():%Y%m%dT%H%M}_syntitan_{a.label}.jsonl"
        done = set()
    print(f"입력 {len(qs)}건 · 모델 {base.model_name} · 규칙 문서 v{rules.version()} · 커밋 {_commit()} → {out.name}")
    finished = run(llm, qs, out, data=lambda: (props, travel), done=done, session_prefix=a.label)
    meta = {"label": a.label, "모델": f"Gemini {base.model_name} (temperature 0)", "규칙 문서": f"v{rules.version()}",
            "커밋": _commit(), "매물": f"{len(props)}개", "실제 호출": f"{llm.calls}회",
            "상태": "완료" if finished else f"한도로 멈춤 — 이어 하기: --resume {out}"}
    md = summary_md(load_rows(out), meta, cats, rubric, before)
    out.with_suffix(".md").write_text(md, encoding="utf-8")
    print("\n" + md)
    return 0 if finished else 2


if __name__ == "__main__":
    raise SystemExit(main())
