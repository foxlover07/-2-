"""Syntitan Ready for Agent 사례 패키지 실행 (사용자_매뉴얼.md 의 순서를 따른다).

1. 보완 전 확인: agent_questions.csv 의 입력을 **그대로** 하나씩 새 대화로 보내고 답을 보관한다 (프로필 없음).
2. 검토·보강: cases.csv 를 보고 대응을 정한다 → rubric.jsonl (판정 기준). 자료(규칙 문서)만 고친다.
3. 보완 후 확인: 같은 입력을 같은 방식으로 다시 보내 1과 비교한다.

지킬 것 (매뉴얼):
- 챗봇에는 agent_questions.csv 의 입력만 보낸다. cases.csv 는 챗봇이 읽는 자료(docs/chatbot-rules.md)에 넣지 않는다.
- 1과 3 사이에는 자료만 바꾼다. 모델·지시문(app/agent/llm.py 의 프롬프트 틀)·도구(코드)는 그대로 둔다.
  → 결과표에 규칙 문서 버전과 커밋을 남겨, 바뀐 것이 자료뿐인지 확인할 수 있게 한다.

판정은 rubric.jsonl ({"case_id", "expect": {...}}) 로 한다. expect 키는 L4 대화 판정(eval.runner.check_l4_turn)과 같다.
답 원문에는 매물 주소가 들어갈 수 있어 결과 jsonl 은 커밋하지 않는다. 요약 표(md)에는 개수와 id 만 쓴다.
"""

from __future__ import annotations

import csv
import json
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.agent import tools
from app.agent.graph import build_graph, run_turn
from app.agent.llm import AgentLLM, LLMError
from app.agent.schemas import AgentProfile
from eval.cases_check import L4_KEYS, PROFILE_FIELDS, buildings_by_university
from eval.runner import QuotaStop, check_l4_turn

PKG = Path(__file__).resolve().parent / "syntitan"


def base_id(case_id: str) -> str:
    """'C-001-1' → 'C-001' (같은 문제를 다르게 표현한 입력)."""
    parts = case_id.split("-")
    return "-".join(parts[:2]) if len(parts) > 2 else case_id


def load_questions(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [{"case_id": r["case_id"].strip(), "input": r["input"]} for r in csv.DictReader(f)]


def load_categories(path: Path) -> dict[str, str]:
    """사례 ID → 분류 (요약 표용. 챗봇에는 주지 않는다)."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r["사례 ID"].strip(): r["분류"].strip() for r in csv.DictReader(f)}


def load_rubric(path: Path | None) -> dict[str, dict[str, Any]]:
    if path is None or not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            out[r["case_id"]] = r["expect"]
    return out


def check_rubric(path: Path) -> list[str]:
    """판정 기준 형식 검사: 판정 키·칸 이름·학교가 실행기·규칙 문서와 맞는지."""
    errs: list[str] = []
    unis = set(buildings_by_university())
    seen: set[str] = set()
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        r = json.loads(line)
        cid, e = r.get("case_id", f"#{i}"), r.get("expect", {})
        if cid in seen:
            errs.append(f"{cid}: 중복")
        seen.add(cid)
        if not r.get("rules"):
            errs.append(f"{cid}: rules 없음")
        errs += [f"{cid}: 모르는 판정 키 {k}" for k in set(e) - L4_KEYS]
        for w in ("when_zero_left", "when_some_left"):
            errs += [f"{cid}: {w} 의 모르는 키 {k}" for k in set(e.get(w, {})) - {"applied", "exclusions_count", "asks", "starts_with"}]
        for f, v in (e.get("profile") or {}).items():
            if f.split(".")[0] not in PROFILE_FIELDS:
                errs.append(f"{cid}: 모르는 칸 {f}")
            if f == "university" and v is not None and v not in unis:
                errs.append(f"{cid}: 지원하지 않는 학교 {v}")
    return errs


def run(llm: AgentLLM, questions: list[dict[str, str]], out_path: Path, *, data: Callable[[], Any],
        done: set[str] = frozenset(), session_prefix: str = "syn", log: Callable[[str], None] = print) -> bool:
    """입력마다 새 대화(새 session_id, 프로필 없음)로 한 턴 보내고 한 줄씩 기록한다. 한도에 걸리면 False."""
    g = build_graph(lambda: llm, data)
    with out_path.open("a", encoding="utf-8") as f:
        for q in questions:
            if q["case_id"] in done:
                continue
            t0 = time.monotonic()
            calls0 = getattr(llm, "calls", 0)
            try:
                state = run_turn(g, f"{session_prefix}-{q['case_id']}", q["input"], None)
                err = None
            except QuotaStop as e:
                log(f"한도에 걸려 멈춤 ({e}): {q['case_id']} 부터 이어서 돌리면 됩니다 (--resume).")
                return False
            except LLMError as e:
                state, err = {}, f"LLMError:{e.kind}"
            except Exception as e:  # noqa: BLE001 — 끝까지 돌리고 오류로 센다
                state, err = {}, f"{type(e).__name__}: {str(e)[:200]}"
            prof = AgentProfile.model_validate(state["current_profile"]) if state.get("current_profile") else AgentProfile()
            ex = state.get("extraction") or {}
            row = {
                "case_id": q["case_id"], "base_id": base_id(q["case_id"]), "variant": q["case_id"] != base_id(q["case_id"]),
                "intent": state.get("intent"), "scope_topic": ex.get("scope_topic"), "status": state.get("status"),
                "asks": state.get("asks"), "recommended": bool(state.get("recommended")),
                "exclusion_applied": bool(state.get("exclusion_applied")), "exclusion_blocked": bool(state.get("exclusion_blocked")),
                "exclusions": len(tools.all_conditions(prof.exclusions)), "profile_changed": bool(state.get("profile_changed")),
                "source": (state.get("trace") or {}).get("explanation_source"),
                "calls": getattr(llm, "calls", 0) - calls0, "s": round(time.monotonic() - t0, 1), "error": err,
                "response": state.get("response", ""), "state": _slim(state),
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            log(f"{q['case_id']}: {row['intent']} / {row['status']} ({row['s']}s){' — ' + err if err else ''}")
    return True


def _slim(state: dict[str, Any]) -> dict[str, Any]:
    """나중에 판정(check_l4_turn)에 필요한 상태만."""
    keys = ("intent", "status", "asks", "recommended", "exclusion_applied", "exclusion_blocked", "current_profile",
            "response", "facts", "last_recommendation", "scenario_recommendation", "extraction", "explanation")
    return {k: state.get(k) for k in keys}


def load_rows(path: Path) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            latest[r["case_id"]] = r
    return list(latest.values())


def grade(rows: list[dict[str, Any]], rubric: dict[str, dict[str, Any]]) -> dict[str, dict[str, bool]]:
    """판정 기준이 있는 입력만. 입력의 case_id 로 찾고, 없으면 원래 사례(base_id)의 기준을 쓴다."""
    out = {}
    for r in rows:
        e = rubric.get(r["case_id"]) or rubric.get(r["base_id"])
        if e is None:
            continue
        if r.get("error"):
            out[r["case_id"]] = {"error": False}
            continue
        out[r["case_id"]] = check_l4_turn(e, r["state"], AgentProfile())
    return out


def summary_md(rows: list[dict[str, Any]], meta: dict[str, Any], categories: dict[str, str],
               rubric: dict[str, dict[str, Any]], before: list[dict[str, Any]] | None = None) -> str:
    lines = [f"# Syntitan 사례 실행 결과 — {meta.get('label', '')}", ""]
    lines += [f"- {k}: {v}" for k, v in meta.items() if k != "label"]
    lines += ["", f"입력 {len(rows)}건 (원래 사례 {sum(not r['variant'] for r in rows)} · 다른 표현 {sum(r['variant'] for r in rows)})", ""]
    lines += ["## 챗봇이 어떻게 처리했나 (판정 아님)", "", "| 처리 | 건수 |", "|---|---|"]
    kind = Counter(_kind(r) for r in rows)
    lines += [f"| {k} | {v} |" for k, v in kind.most_common()]
    if rubric:
        g = grade(rows, rubric)
        gb = grade(before, rubric) if before else None

        def ok(gr: dict[str, dict[str, bool]], ids: list[str]) -> tuple[int, int]:
            hit = [i for i in ids if i in gr]
            return sum(all(gr[i].values()) for i in hit), len(hit)

        lines += ["", "## 판정 (rubric.jsonl)", "", "| 묶음 | " + ("보완 전 | 보완 후 |" if gb else "통과 |"),
                  "|---|---|" + ("---|" if gb else "")]
        groups: dict[str, list[str]] = {"전체": [r["case_id"] for r in rows]}
        groups["원래 사례"] = [r["case_id"] for r in rows if not r["variant"]]
        groups["다른 표현"] = [r["case_id"] for r in rows if r["variant"]]
        for cat in sorted({categories.get(r["base_id"], "미분류") for r in rows}):
            groups[cat] = [r["case_id"] for r in rows if categories.get(r["base_id"], "미분류") == cat]
        for name, ids in groups.items():
            a = ok(g, ids)
            if not a[1]:
                continue
            cell = f"{a[0]}/{a[1]}"
            if gb:
                b = ok(gb, ids)
                lines.append(f"| {name} | {b[0]}/{b[1]} | {cell} |")
            else:
                lines.append(f"| {name} | {cell} |")
        fails = sorted(i for i, c in g.items() if not all(c.values()))
        if fails:
            lines += ["", "## 실패한 입력", "", "| id | 분류 | 실패한 검사 |", "|---|---|---|"]
            by = {r["case_id"]: r for r in rows}
            for i in fails:
                bad = ", ".join(k for k, v in g[i].items() if not v)
                lines.append(f"| {i} | {categories.get(by[i]['base_id'], '')} | {bad} |")
    errs = [r["case_id"] for r in rows if r.get("error")]
    if errs:
        lines += ["", f"오류 {len(errs)}건: {', '.join(errs)}"]
    return "\n".join(lines) + "\n"


def _kind(r: dict[str, Any]) -> str:
    if r.get("error"):
        return "오류"
    if r["intent"] == "out_of_scope":
        return f"범위 밖 안내 ({r.get('scope_topic') or '-'})"
    if r["exclusion_blocked"]:
        return "제외 조건: 0개 남아 적용 안 함"
    if r["exclusion_applied"]:
        return "제외 조건 적용"
    if r["intent"] == "exclude":
        return "제외 조건: 확인 불가·현장 확인 안내"
    if r["status"] == "need_info":
        return "필수 조건 되묻기"
    if r["recommended"]:
        return "추천"
    return f"기타 ({r['intent']} / {r['status']})"
