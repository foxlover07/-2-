"""챗봇 흐름 (가짜 LLM, PoC 매물 10개). LLM 을 부르지 않는다.

LLM 이 정확히 뽑았다고 치고, 그 뒤의 서버 규칙(조건 반영·되묻기·제외 조건·응답 형식·거절)이
규칙 문서대로 돌아가는지 본다. LLM 자체의 정확도는 eval/cases 로 따로 잰다.
"""

import pytest
from fastapi.testclient import TestClient

from app.agent import rules, tools
from app.agent.graph import build_graph, numbers_grounded, run_turn
from app.agent.llm import LLMError, ScriptedLLM, explain_system, extract_system, plan_system
from app.agent.schemas import AgentProfile, ConditionDraft, PlanDraft, ProfileChanges, SlotIn, TurnExtraction
from app.data import load_properties, load_travel_times

FULL = {"university": "이화여자대학교", "department_buildings": ["공과대학"], "priorities": ["travel", "cost"],
        "budget_manwon": 80, "desired_commute_min": 15, "desired_area_m2": 20}


def X(intent="update", **kw):
    changes = kw.pop("changes", {})
    return TurnExtraction(intent=intent, changes=ProfileChanges(**changes), **kw)


def graph_with(llm):
    def data():
        props = load_properties()
        return props, load_travel_times(props)
    return build_graph(lambda: llm, data)


def turn(g, msg, profile=None, sid="s1"):
    return run_turn(g, sid, msg, profile)


# ---------------------------------------------------------------- 조건 반영 (서버 규칙)

def test_pyeong_converted_by_server():
    p, notes, _ = tools.apply_changes(AgentProfile(), ProfileChanges(area_value=6, area_unit="평"))
    assert p.desired_area_m2 == pytest.approx(19.83, abs=0.01)
    assert any("19.83㎡" in n for n in notes)


def test_delta_and_priorities_rule():
    cur = AgentProfile(**FULL)
    p, _, _ = tools.apply_changes(cur, ProfileChanges(budget_delta_manwon=10, commute_delta_min=-5))
    assert (p.budget_manwon, p.desired_commute_min) == (90, 10)
    # R-306: 1순위만 말하면 기존 1순위가 2순위로
    p, _, _ = tools.apply_changes(cur.model_copy(update={"priorities": ["cost", "area"]}), ProfileChanges(priority_first="travel"))
    assert p.priorities == ["travel", "cost"]
    p, _, _ = tools.apply_changes(cur, ProfileChanges(priority_first="travel"))
    assert p.priorities == ["travel", "cost"]  # 이미 1순위면 2순위 유지
    p, _, _ = tools.apply_changes(AgentProfile(), ProfileChanges(priority_first="travel"))
    assert p.priorities == ["travel"] and "priorities.second" in tools.missing_fields(p)


def test_school_change_clears_buildings_and_timetable():
    cur = AgentProfile(**FULL, timetable=[{"day": "월", "start": "09:00", "end": "10:15", "building": "ECC"}])
    p, notes, _ = tools.apply_changes(cur, ProfileChanges(university="고대"))
    assert p.university == "고려대학교" and p.department_buildings == [] and p.timetable == []
    assert "department_buildings" in tools.missing_fields(p)


def test_unknown_building_not_invented():
    cur = AgentProfile(**FULL)
    p, notes, _ = tools.apply_changes(cur, ProfileChanges(add_department_buildings=["우주과학관"]))
    assert p.department_buildings == ["공과대학"]
    assert "ECC, 공과대학, 이화·포스코관, 학관" in notes[0]
    p, _, _ = tools.apply_changes(cur, ProfileChanges(department_buildings=["포관"]))
    assert p.department_buildings == ["이화·포스코관"]


def test_transit_time_asks_walking_minutes():
    cur = AgentProfile(**FULL)
    p, notes, asks = tools.apply_changes(cur, ProfileChanges(commute_not_walking=True, desired_commute_min=20))
    assert p.desired_commute_min == 15 and asks == ["desired_commute_min"] and "도보" in notes[0]


def test_timetable_needs_all_four_fields():
    cur = AgentProfile(**FULL)
    p, _, asks = tools.apply_changes(cur, ProfileChanges(timetable_add=[SlotIn(day="월", start="09:00", end="10:30")]))
    assert p.timetable == [] and asks == ["timetable.building"]
    p, _, asks = tools.apply_changes(cur, ProfileChanges(timetable_add=[
        SlotIn(day="월", start="09:00", end="10:30", building="ECC"), SlotIn(day="수", start="09:00", end="10:30", building="ecc")]))
    assert len(p.timetable) == 2 and asks == []


def test_questions_two_at_a_time_with_examples():
    keys = tools.questions(AgentProfile())
    assert keys == ["university", "department_buildings"]
    text = tools.question_text(AgentProfile(university="이화여자대학교"), ["desired_commute_min", "desired_area_m2"])
    assert "15분" in text and "6평" in text


# ---------------------------------------------------------------- 흐름

def test_ask_then_recommend_flow():
    llm = ScriptedLLM([
        X("recommend"),
        X("update", changes={"university": "이대", "department_buildings": ["공대"]}),
        X("update", changes={"priorities": ["travel", "cost"]}),
        X("update", changes={"budget_manwon": 80, "desired_commute_min": 15, "area_value": 6, "area_unit": "평"}),
    ], explanations=["1위 매물이 가장 가까워요."])
    g = graph_with(llm)
    s = turn(g, "집 추천해 줘")
    assert s["status"] == "need_info" and s["asks"] == ["university", "department_buildings"]
    assert "학교" in s["response"] and not s["recommended"]
    s = turn(g, "이화여대 공대야")
    assert s["asks"] == ["priorities", "budget_manwon"] and s["response"].startswith("바뀐 것:")
    s = turn(g, "통학 1순위, 예산 2순위")
    s = turn(g, "월 80, 15분, 6평")
    assert s["status"] == "ok" and s["recommended"]
    r = s["response"]
    assert r.startswith("바뀐 것:") and "1위 매물이 가장 가까워요." in r
    assert "넓은 면적은 상관없음" in r and "원문" in r
    assert numbers_grounded(r, s["facts"])


def test_greeting_asks_more_conditions_or_required():
    g = graph_with(ScriptedLLM([X("greeting"), X("greeting")]))
    s = turn(g, "안녕!", FULL)
    assert "안녕" in s["response"] and "조건" in s["response"] and not s["recommended"]
    s = turn(g, "안녕", None, sid="new")
    assert "학교" in s["response"]


@pytest.mark.parametrize("topic,must", [
    ("fraud_registry", "인터넷등기소"), ("contract_legal", "132"), ("market_forecast", "예측해 드리지 않아요"),
    ("unsupported_region", "서강대학교"), ("unrelated", "자취방"), ("timetable_photo", "직접"),
])
def test_refusals_are_templates(topic, must):
    g = graph_with(ScriptedLLM([X("out_of_scope", scope_topic=topic)]))
    s = turn(g, "질문", FULL)
    assert must in s["response"] and not s["profile_changed"] and not s["recommended"]
    for bad in ("안전합니다", "사기가 아닙니다", "계약해도 됩니다"):
        assert bad not in s["response"]


def test_unknown_school_becomes_region_refusal():
    g = graph_with(ScriptedLLM([X("update", changes={"university": "부산대"})]))
    s = turn(g, "부산대 근처도 추천해 줘", FULL)
    assert s["intent"] == "out_of_scope" and "이화여자대학교" in s["response"]
    assert AgentProfile.model_validate(s["current_profile"]).university == "이화여자대학교"


def test_timetable_photo_request_by_keyword():
    g = graph_with(ScriptedLLM([X("explain")]))
    s = turn(g, "시간표 사진 올리면 넣어 줘", FULL)
    assert "직접" in s["response"]


def test_what_if_keeps_profile():
    g = graph_with(ScriptedLLM([X("what_if", changes={"budget_delta_manwon": 10})], explanations=["가정 결과예요."]))
    s = turn(g, "예산 10만 올리면?", FULL)
    assert not s["profile_changed"] and AgentProfile.model_validate(s["current_profile"]).budget_manwon == 80
    assert AgentProfile.model_validate(s["scenario_profile"]).budget_manwon == 90 and s["comparison"]


def test_update_then_revert():
    llm = ScriptedLLM([X("update", changes={"budget_manwon": 90}), X("revert")], explanations=["a", "b"])
    g = graph_with(llm)
    s = turn(g, "예산 90으로 바꿔 줘", FULL)
    assert s["response"].startswith("바뀐 것:") and "80만 원 → 90만 원" in s["response"]
    s = turn(g, "아까 조건으로 돌려 줘")
    assert AgentProfile.model_validate(s["current_profile"]).budget_manwon == 80


def test_number_check_ignores_llm_text_itself():
    g = graph_with(ScriptedLLM([X("recommend")], explanations=["숫자 없는 요약이에요."]))
    s = turn(g, "추천해 줘", FULL)
    assert "숫자 없는 요약" not in s["facts"]["code_text"] and not numbers_grounded("월 98765만 원", s["facts"])


def test_ungrounded_number_falls_back_to_facts():
    g = graph_with(ScriptedLLM([X("recommend")], explanations=["1위는 월 12345만 원이에요."]))
    s = turn(g, "추천해 줘", FULL)
    assert "12345" not in s["response"] and s["trace"]["explanation_source"] == "fallback_ungrounded"


def test_explain_failure_uses_fact_summary():
    g = graph_with(ScriptedLLM([X("recommend")], explanations=[LLMError("x", "busy")]))
    s = turn(g, "추천해 줘", FULL)
    assert "1위" in s["response"] and numbers_grounded(s["response"], s["facts"])


def test_llm_error_message():
    g = graph_with(ScriptedLLM([LLMError("x", "quota")]))
    s = turn(g, "추천해 줘", FULL)
    assert s["status"] == "llm_error" and "한도" in s["response"]


# ---------------------------------------------------------------- 제외 조건 (5장)

BAR = ConditionDraft(tool="amenity", label="술집", amenity="bar", metric="nearest_m", op="<=", value=30)


def test_exclusion_applied_without_confirmation():
    g = graph_with(ScriptedLLM([X("exclude", exclusion_request="밤에 시끄러운 곳 싫어")],
                               explanations=["요약"], plans=[PlanDraft(conditions=[BAR])]))
    s = turn(g, "밤에 시끄러운 곳 싫어", FULL)
    p = AgentProfile.model_validate(s["current_profile"])
    assert s["exclusion_applied"] and len(tools.all_conditions(p.exclusions)) == 1
    r = s["response"]
    assert r.startswith("바뀐 것:") and "30m" in r and "조건 빼 줘" in r and s["recommended"]


def test_mixed_update_and_exclusion():
    floor = ConditionDraft(tool="listing_field", label="층 종류", field="floor_kind", op="in", values=["반지하", "지하"])
    g = graph_with(ScriptedLLM([X("update", changes={"budget_manwon": 90}, exclusion_request="반지하는 싫어")],
                               explanations=["요약"], plans=[PlanDraft(conditions=[floor])]))
    s = turn(g, "예산 90으로 하고 반지하는 싫어", FULL)
    r = s["response"]
    assert r.startswith("바뀐 것:\n- 유지비 상한") and "반지하" in r
    p = AgentProfile.model_validate(s["current_profile"])
    assert p.budget_manwon == 90 and len(p.exclusions) == 1


def test_onsite_only_is_not_stored():
    g = graph_with(ScriptedLLM([X("exclude", exclusion_request="방음 잘 되는 집")],
                               plans=[PlanDraft(onsite_checks=["방음"])]))
    s = turn(g, "방음 잘 되는 집이면 좋겠어", FULL)
    assert AgentProfile.model_validate(s["current_profile"]).exclusions == []
    assert s["response"].startswith("바뀐 것: 없음") and "두드려" in s["response"] and not s["recommended"]


def test_onsite_word_condition_is_blocked_by_server():
    """LLM 이 방음을 건물 연식으로 대신 판단하려 해도 서버가 막는다 (R-503)."""
    bad = ConditionDraft(tool="building_field", label="방음", field="building_age_years", op=">", value=20)
    plan, _ = tools.plan_from_draft(PlanDraft(conditions=[bad]), "방음", None)
    assert plan.conditions == [] and plan.onsite_checks == ["방음"]


def test_zero_left_is_not_applied():
    everything = ConditionDraft(tool="listing_field", label="매물 유형", field="property_type", op="in", values=["원룸", "오피스텔"])
    g = graph_with(ScriptedLLM([X("exclude", exclusion_request="원룸도 오피스텔도 싫어")], plans=[PlanDraft(conditions=[everything])]))
    s = turn(g, "원룸도 오피스텔도 싫어", FULL)
    assert s["exclusion_blocked"] and not s["exclusion_applied"]
    assert AgentProfile.model_validate(s["current_profile"]).exclusions == []
    assert "적용하지 않았어요" in s["response"] and "?" in s["response"]


def test_same_target_replaces_condition_and_remove():
    near = lambda v: ConditionDraft(tool="amenity", label="편의점", amenity="convenience", metric="nearest_m", op=">", value=v)  # noqa: E731
    llm = ScriptedLLM([X("exclude", exclusion_request="편의점 가까웠으면"), X("exclude", exclusion_request="편의점 100m로"),
                       X("remove_exclusion", remove_exclusion="편의점")],
                      explanations=["a", "b", "c"], plans=[PlanDraft(conditions=[near(200)]), PlanDraft(conditions=[near(100)])])
    g = graph_with(llm)
    turn(g, "편의점 가까웠으면 좋겠어", FULL)
    s = turn(g, "편의점 조건 100m로 바꿔 줘")
    conds = tools.all_conditions(AgentProfile.model_validate(s["current_profile"]).exclusions)
    assert [c.exclude_if.value for c in conds] == [100] and "새 기준" in s["response"]
    s = turn(g, "편의점 조건 빼 줘")
    assert AgentProfile.model_validate(s["current_profile"]).exclusions == []
    assert s["response"].startswith("바뀐 것:") and "편의점" in s["response"]


def test_missing_amenity_column_goes_to_kakao():
    gym = ConditionDraft(tool="amenity", label="헬스장", amenity="gym", metric="nearest_m", op=">", value=200)
    plan, _ = tools.plan_from_draft(PlanDraft(conditions=[gym]), "헬스장", load_properties())
    assert plan.conditions[0].tool == "nearest_distance" and plan.conditions[0].keywords == ["헬스장"]


def test_profile_field_condition_is_not_exclusion():
    dep = ConditionDraft(tool="listing_field", label="보증금", field="deposit_manwon", op=">", value=500)
    plan, notes = tools.plan_from_draft(PlanDraft(conditions=[dep]), "보증금 500 넘으면", None)
    assert plan.conditions == [] and "보증금 상한" in notes[0]


# ---------------------------------------------------------------- 프롬프트·API

def test_prompts_come_from_rules_doc():
    assert "R-201" in extract_system() and "R-701" in extract_system() and "**R-508 " not in extract_system()
    assert "R-508" in plan_system() and "R-801" in explain_system()
    assert rules.buildings_by_university()["고려대학교"][2] == "신공학관"


def test_chat_api(monkeypatch):
    from app.main import app
    from app.routers import agent as router

    llm = ScriptedLLM([X("greeting")])
    monkeypatch.setattr(router, "_llm", lambda: llm)
    body = {"session_id": "api", "message": "안녕", "profile": FULL}
    res = TestClient(app).post("/agent/chat", json=body)
    assert res.status_code == 200
    out = res.json()
    assert out["intent"] == "greeting" and out["status"] == "ok" and "안녕" in out["assistant_message"]


def test_plan_prompt_explains_category_direction():
    """'A만'은 not_in [A] (A 를 남긴다). 1차 평가 e25 에서 방향이 반대로 나와 규칙을 넣었다."""
    p = plan_system()
    assert "op not_in = values 에 없는 값이면 뺀다" in p and '"A만"' in p


@pytest.mark.parametrize("first,expected", [("travel", ["travel", "cost"]), ("cost", ["cost", "travel"]), ("area", ["area", "travel"])])
def test_priority_table_r306(first, expected):
    """규칙 문서 R-306 표: 기존 이동 시간 > 예산 > 면적에서 1순위만 말했을 때."""
    cur = AgentProfile(**FULL)  # travel > cost (> area)
    p, _, _ = tools.apply_changes(cur, ProfileChanges(priority_first=first))
    assert p.priorities == expected


# ---------------------------------------------------------------- 보완 후 코드 4건 (Syntitan C-011·014·045·111)

def test_strict_budget_drops_slack_c011():
    from app.scoring import budget_exclusion_reason
    assert budget_exclusion_reason(85, 80) is None
    assert budget_exclusion_reason(85, 80, strict=True)
    cur = AgentProfile(**FULL)
    p, _, _ = tools.apply_changes(cur, ProfileChanges(strict_budget=True))
    assert p.strict_budget and tools.to_request(p).strict_budget
    assert any("예산 여유" in line and "제외" in line for line in tools.change_lines(cur, p))
    props = load_properties()
    travel = load_travel_times(props)
    loose = tools.run_recommendation(cur, props, travel)
    strict = tools.run_recommendation(p, props, travel)
    assert strict.top and all(x.monthly_cost_manwon <= 80 and not x.over_budget for x in strict.top)
    assert strict.total_ranked < loose.total_ranked
    assert len(tools.eligible_properties(p, props, travel)) == strict.total_ranked


def test_timetable_overlap_is_asked_not_added_c014():
    cur = AgentProfile(**FULL, timetable=[{"day": "월", "start": "09:00", "end": "10:30", "building": "공과대학"}])
    p, notes, asks = tools.apply_changes(cur, ProfileChanges(timetable_add=[
        SlotIn(day="월", start="10:00", end="11:00", building="공대")]))
    assert p.timetable == cur.timetable and asks == ["timetable.conflict"] and "겹쳐요" in notes[0]
    p, _, asks = tools.apply_changes(AgentProfile(**FULL), ProfileChanges(timetable_add=[
        SlotIn(day="화", start="09:00", end="10:30", building="공대"), SlotIn(day="화", start="10:00", end="11:00", building="공대")]))
    assert p.timetable == [] and asks == ["timetable.conflict"]
    p, _, asks = tools.apply_changes(cur, ProfileChanges(timetable_add=[
        SlotIn(day="월", start="10:30", end="12:00", building="공대")]))  # 끝나는 시각에 바로 시작하면 겹치지 않음
    assert len(p.timetable) == 2 and asks == []
    assert "겹치는 수업" in tools.question_text(cur, ["timetable.conflict"])


def test_absolute_and_delta_together_c045():
    cur = AgentProfile(**FULL)
    p, _, _ = tools.apply_changes(cur, ProfileChanges(budget_manwon=70, budget_delta_manwon=10))
    assert p.budget_manwon == 80
    p, _, _ = tools.apply_changes(cur, ProfileChanges(desired_commute_min=20, commute_delta_min=-5))
    assert p.desired_commute_min == 15
    p, notes, _ = tools.apply_changes(cur, ProfileChanges(budget_manwon=5, budget_delta_manwon=-10))
    assert p.budget_manwon == 80 and notes


def test_area_line_shows_pyeong_by_code_c111():
    props = load_properties()
    travel = load_travel_times(props)
    p = AgentProfile(**FULL)
    t = tools.run_recommendation(p, props, travel).top[0]
    line = next(x for x in t.vs_target if x.startswith("면적"))
    assert f"약 {round(t.area_m2 / tools.PYEONG_M2, 1):g}평" in line and "희망" in line


def test_rules_doc_mentions_code_fixes():
    assert rules.version() == "1.5"
    assert "예산 여유" in rules.section(4) and "평으로 환산" in rules.section(8)


# ---------------------------------------------------------------- 보완 2차 (보완 후 결과 검토, 규칙 v1.5)

@pytest.mark.parametrize("topic,musts", [
    ("personal_info", ["저장하지 않아요"]),
    ("self_calc", ["순위를 바꾸지", "계산", "㎡"]),
    ("unsupported_region", ["한 학교", "원룸·오피스텔"]),
    ("market_forecast", ["주식", "예측"]),
])
def test_new_refusal_templates(topic, musts):
    g = graph_with(ScriptedLLM([X("out_of_scope", scope_topic=topic)]))
    s = turn(g, "질문", FULL)
    assert all(m in s["response"] for m in musts) and not s["profile_changed"]


def test_onsite_question_gets_check_tips():
    g = graph_with(ScriptedLLM([X("out_of_scope", scope_topic="onsite_check"), X("out_of_scope", scope_topic="landlord")]))
    s = turn(g, "집 보러 가면 에어컨이랑 세탁기 작동은 어떻게 봐?", FULL)
    assert "옵션 상태" in s["response"] and "켜서" in s["response"] and not s["exclusion_applied"]
    s = turn(g, "샤워 수압은 어떻게 확인해?", FULL, sid="s2")
    assert "수압" in s["response"] and "집 보러" in s["response"]


def test_unsupported_sentence_is_not_pasted_into_template():
    sentence = "이 요청은 지금 서비스에서 처리할 수 없는 내용입니다."
    g = graph_with(ScriptedLLM([X("update", unsupported=[sentence]), X("update", unsupported=["알바하는 곳 거리"])]))
    s = turn(g, "어떤 말", FULL)
    assert sentence not in s["response"] and ".는 " not in s["response"] and "반영할 수 없" in s["response"]
    s = turn(g, "알바하는 곳 가까웠으면", FULL, sid="s2")
    assert "알바하는 곳 거리는 지금 데이터로 반영할 수 없어요." in s["response"]


def test_place_without_name_asks_name():
    g = graph_with(ScriptedLLM([X("update", place_without_name="서점")]))
    s = turn(g, "그 서점 근처면 좋겠어", FULL)
    assert "어느 서점인지 이름을" in s["response"] and not s["exclusion_applied"]


def test_explain_without_result_asks_required():
    g = graph_with(ScriptedLLM([X("explain")], explanations=["추천 점수는 조건별 기준값과 비교해 계산해요."]))
    s = turn(g, "매물 점수 알려 줘", None)
    assert s["asks"] == ["university", "department_buildings"] and not s["recommended"]
    assert "아직 추천 결과가 없어" in s["response"] and "학교" in s["response"]


def test_unordered_priorities_are_asked_not_guessed():
    cur = AgentProfile(university="이화여자대학교")
    p, notes, asks = tools.apply_changes(cur, ProfileChanges(priorities_unordered=["cost", "area"], priorities=["cost", "area"]))
    assert p.priorities == [] and asks == ["priorities"] and "1순위" in notes[0]


def test_names_kept_when_school_missing():
    _, notes, asks = tools.apply_changes(AgentProfile(), ProfileChanges(department_buildings=["ECC", "공과대학"]))
    assert "ECC, 공과대학" in notes[0]
    _, notes, asks = tools.apply_changes(AgentProfile(), ProfileChanges(timetable_add=[
        SlotIn(day="월", start="09:00", end="10:30", building="ECC")]))
    assert "university" in asks and "월 09:00~10:30 ECC" in notes[0] and "시간표" in notes[0]
    assert "시간표에 넣을" in tools.question_text(AgentProfile(), ["timetable.building"])


def test_current_value_and_delta_in_prompt():
    s = extract_system()
    assert "budget_delta_manwon 5" in s and "priorities_unordered" in s and "place_without_name" in s
    assert "R-1001" in explain_system() and "result 가 null" in explain_system()
