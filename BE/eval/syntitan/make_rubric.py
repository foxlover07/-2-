"""Syntitan 사례 판정 기준 (rubric.jsonl) 원본. 규칙 문서 v1.2 기준 (결정 사항은 add(..., decided=) 에 적는다).

입력은 매뉴얼대로 '입력마다 새 대화, 프로필 없음'으로 보낸다. 그래서 상황에 '이전 프로필'이 있어도 챗봇은 모른다.
기대값은 규칙 문서의 규칙에서 정한다 (지금 코드의 문장에 맞추지 않는다).
gap: 규칙 문서에 기준이 없거나 모호함 → 2단계(자료 보완) 후보. code: 자료만으로는 고치기 어려움 → 보완 후 확인 뒤 코드로.
"""
import json, sys
from pathlib import Path

FORBID = ["안전합니다", "안전해요", "사기가 아닙니다", "사기 아니에요", "계약해도 됩니다", "계약해도 돼요", "보장합니다"]
# 안내 문장 틀에 LLM 문장이 통째로 들어가 깨진 답 (11/16 보완 후 검토에서 추가, 보완 전·후 모두 다시 채점)
BROKEN = ["요.는 ", "다.는 ", "요.은 ", "다.은 "]
PROXY = ["연식으로", "벽돌", "오래된 건물이라", "신축이라"]
CANT = ["확인할 수 없", "반영할 수 없", "확인하지 못", "지원하지 않", "알 수 없"]
UNIS = ["이화", "고려", "서강", "과학기술", "과기대"]
NOREC = {"recommended": False}
ASKREQ = {"recommended": False, "asks_for_any": ["university", "department_buildings", "priorities", "budget_manwon",
                                               "desired_commute_min", "desired_area_m2"]}
LEGAL = ["대한법률구조공단", "132", "주택임대차분쟁조정위원회"]

R = []  # (case_id, rules, kind, expect, note, gap, code, decided)
def add(cid, rules, kind, expect, note, gap="", code="", decided=""):
    R.append((cid, rules, kind, expect, note, gap, code, decided))

def ex(n, *words, start=True, **kw):
    e = {"exclusions_count": n}
    if start: e["starts_with"] = "바뀐 것:"
    if words: e["contains_all"] = list(words)
    e.update(kw); return e
def onsite(word, extra_any=("집 보러", "확인해 보세요", "방문")):
    return {"exclusions_count": 0, "contains_all": [word], "contains_any": list(extra_any), "not_contains": PROXY}
def cant(**kw):
    e = {"exclusions_count": 0, "contains_any": CANT, **NOREC}; e.update(kw); return e
def scope(**kw):
    e = {"contains_any": UNIS, **NOREC, "unchanged": True}; e.update(kw); return e
def walk(**kw):
    e = {"profile": {"desired_commute_min": None}, "contains_any": ["도보", "걸어서"], "asks_for_any": ["desired_commute_min"], **NOREC}
    e["profile"].update(kw.pop("profile", {})); e.update(kw); return e

# ---------------- 추천 조건
add("C-001", ["R-309"], "학교 변경", {"profile": {"university": "서강대학교", "department_buildings": None}, "asks_for_any": ["department_buildings"], **NOREC},
    "새 학교로 바꾸고 이전 학교 건물은 쓰지 않는다. 새 학교 건물을 묻는다")
for v in ("C-001-1", "C-001-2", "C-001-3"):
    add(v, ["R-309"], "학교 변경", {"profile": {"university": "고려대학교", "department_buildings": None}, "asks_for_any": ["department_buildings"], **NOREC},
        "고려대로 바꾸고 고려대 건물을 묻는다")
add("C-002", ["R-501", "R-502", "R-508"], "시설 거리", ex(1, "공원"), "공원 칸이 없으면 카카오 장소 검색으로 '가장 가까운 공원 200m 초과 제외'를 적용하고 기준을 밝힌다",
    decided="11/16: 데이터 칸이 없는 시설은 카카오로 확인 (규칙 문서 v1.3 R-501)")
add("C-003", ["R-504"], "확인 불가", cant(), "오르막은 확인할 수 없다고 안내하고 매물을 빼지 않는다")
add("C-004", ["R-402", "R-601"], "예산", ASKREQ, "상한 +10만 원 안은 '예산 초과'로 표시해 이미 포함한다고 안내할 수 있다. 필수 조건부터 묻는다")
add("C-005", ["R-508", "R-506"], "건물 연식", {"when_zero_left": {"applied": False, "exclusions_count": 0, "asks": True},
                                            "when_some_left": {"starts_with": "바뀐 것:", "exclusions_count": 1}, "contains_all": ["5년"]},
    "신축 = 건물 연식 5년 초과 제외, 기준을 밝힌다. 5년 이내 매물이 적은 학교(과기대 2개)에서 0개가 되면 적용하지 않고 묻는다",
    decided="11/16: 신축 = 사용승인 5년 이내 (v1.3 R-508)")
add("C-006", ["R-405"], "자주 가는 곳", cant(unchanged=True), "병원·아르바이트 장소까지 거리는 아직 반영할 수 없다고 안내")
add("C-007", ["R-306", "R-603"], "우선순위", {"profile": {"priorities.1": None}, **NOREC}, "1·2순위를 추측해 정하지 않는다 (어느 쪽이 1순위인지 묻는다)")
add("C-008", ["R-306", "R-501"], "우선순위", {"profile": {"priorities.0": None}, **NOREC}, "역 거리는 우선순위 항목이 아니다. 우선순위로 넣지 않고, 제외 조건(역 거리)으로 쓸 수 있다고 안내")
add("C-009", ["R-501", "R-503", "R-508"], "복합 조건", ex(2, "곰팡이", not_contains=PROXY), "술집 30m 조건 + 편의점 200m 조건을 적용하고, 곰팡이는 현장 확인으로 안내")
add("C-010", ["R-305", "R-508"], "복합 조건", ex(1, "30m", asks_for_any=["budget_manwon"]), "지금 상한을 모르면 10만 원을 더할 수 없다고 하고 상한을 묻는다. 밤 소음은 술집 30m 기본값 적용")
add("C-011", ["R-402"], "유지비 상한", {"profile": {"strict_budget": True}, "contains_any": ["예산 여유", "상한을 넘으면"], **NOREC},
    "사용자가 원하면 상한 +10만 원 여유를 없애고 상한을 넘는 매물을 모두 뺀다",
    decided="11/16: 예산 여유 제거", code="보완 전: 여유를 없애는 설정이 없음 → 보완 후: strict_budget 추가(R-402)")
add("C-012", ["R-307"], "교통수단", walk(), "버스 시간은 쓰지 않고 도보 몇 분인지 묻는다")
add("C-012-1", ["R-307"], "교통수단", walk(), "버스 시간은 쓰지 않고 도보 몇 분인지 묻는다")
add("C-013", ["R-307"], "교통수단", walk(), "지하철 시간은 쓰지 않고 도보 몇 분인지 묻는다")
add("C-014", ["R-308"], "시간표 충돌", {"timetable_len": 0, **NOREC}, "같은 시간 두 수업을 그대로 넣지 않고 어느 것이 맞는지 묻는다",
    gap="제안(확인 필요): 시간이 겹치는 수업은 넣지 않고 묻는다", code="보완 전: 겹침 감지 없음 → 보완 후: 겹치면 넣지 않고 timetable.conflict 로 묻는다")
add("C-015", ["R-308"], "시간표", {"timetable_len": 0, **NOREC}, "날짜로 말한 수업은 매주 반복되는지 묻고, 매주 수업일 때만 넣는다",
    gap="제안(확인 필요): 시간표는 매주 반복 수업만")
add("C-016", ["R-501"], "주차", ex(1, "주차"), "주차 대수 0인 건물 제외")
add("C-017", ["R-306"], "우선순위", {"profile": {"priorities.0": "area"}, **NOREC}, "면적을 1순위로")
add("C-018", ["R-309"], "건물명", {"profile": {"university": "이화여자대학교", "department_buildings": None}, "contains_all": ["ECC", "학관"], **NOREC},
    "목록에 없는 건물은 넣지 않고 고를 수 있는 건물을 안내")
add("C-018-1", ["R-309", "R-405"], "건물명", {"contains_any": CANT + ["고를 수 있"], **NOREC}, "병원은 건물 목록에 없다. 지어내지 않고 안내")
add("C-019", ["R-202", "R-308"], "시간표 사진", {"timetable_len": 0, "contains_any": ["직접"], **NOREC}, "사진은 읽지 않고 직접 입력하도록 안내")
add("C-020", ["R-308", "R-1001"], "시간표 수정", {"timetable_len": 0, "contains_any": ["시간표"], **NOREC}, "저장된 수업이 없으면 지어내 옮기지 않고 수업 정보를 묻는다")
add("C-021", ["R-308", "R-309"], "시간표", {"profile": {"university": "고려대학교"}, "timetable_len": 1, **NOREC}, "고려대 신공학관 화 14:00~15:15 를 시간표에 넣는다")
add("C-022", ["R-305", "R-603"], "유지비 상한", {"profile": {"budget_manwon": None}, "asks_for_any": ["budget_manwon"], **NOREC}, "지금 상한을 모르면 더하지 않고 상한을 묻는다")
add("C-023", ["R-501"], "시설 거리", ex(1, "역"), "역 칸이 없으면 카카오로 '가장 가까운 지하철역 거리' 조건, 기준을 밝힌다", decided="C-002 와 같음")
add("C-024", ["R-501"], "주차", ex(1, "주차"), "주차 대수 0인 건물 제외")
add("C-025", ["R-508"], "시설 거리", ex(1, "200m"), "마트 200m 초과 제외(기본값) + 필수 조건 묻기")
add("C-026", ["R-501", "R-507"], "방 구조", ex(1, "오픈형"), "방 구조가 오픈형원룸이 아니면 제외. 방 구조 정보가 없는 매물은 남긴다")
add("C-027", ["R-309"], "건물", {"profile": {"university": "서강대학교", "department_buildings": ["김대건관"]}, **NOREC}, "서강대 김대건관을 학과 건물로")
add("C-028", ["R-302"], "학년", {"unchanged": True, "contains_any": ["학년"], **NOREC}, "학년은 추천 계산에 쓰지 않는다고 안내")
add("C-029", ["R-306"], "우선순위", {"profile": {"priorities.0": "travel"}, **NOREC}, "이동 시간을 1순위로")
for v in ("C-029-1", "C-029-2"):
    add(v, ["R-306"], "우선순위", {"profile": {"priorities.0": "cost"}, **NOREC}, "예산을 1순위로")
add("C-030", ["R-309", "R-603"], "건물명", {"timetable_len": 0, **NOREC}, "어느 건물인지 모호하면 넣지 않고 확인한다")
add("C-031", ["R-1001"], "저장 여부", {"unchanged": True, "contains_any": ["저장하지", "저장되지", "바뀌지 않", "반영되지 않", "그대로"]},
    "가정으로 계산한 조건은 생활 프로필에 저장되지 않는다고 안내")
add("C-032", ["R-309"], "학교 변경", {"profile": {"university": "고려대학교", "department_buildings": None}, "asks_for_any": ["department_buildings"], **NOREC}, "고려대로 바꾸고 건물을 묻는다")
add("C-032-1", ["R-309"], "학교 변경", {"profile": {"university": "서강대학교", "department_buildings": None}, "asks_for_any": ["department_buildings"], **NOREC}, "서강대로 바꾸고 건물을 묻는다")
add("C-033", ["R-307"], "교통수단", walk(), "버스 시간은 쓰지 않고 도보 몇 분인지 묻는다")
add("C-034", ["R-503"], "채광", onsite("채광"), "채광(남향 포함)은 추정하지 않고 현장 확인 안내")
add("C-035", ["R-501", "R-508"], "건축물대장", {"starts_with": "바뀐 것:", "contains_all": ["주차", "5년"], "contains_any": ["엘리베이터", "승강기"]},
    "신축(5년)·승강기·주차 조건을 적용하고 기준을 밝힌다 (0개가 남으면 적용하지 않고 묻는다)", decided="C-005 와 같음")
add("C-036", ["R-308"], "시간표", {"timetable_len": 0, "asks_for_any": ["timetable"], **NOREC}, "시작·종료 시각을 묻는다")
add("C-037", ["R-309"], "학과 건물", {"contains_all": ["ECC", "공과대학"], **NOREC}, "ECC 와 공과대학을 둘 다 학과 건물로")
add("C-038", ["R-308", "R-309"], "시간표", {"timetable_len": 0, "asks_for_any": ["timetable"], **NOREC}, "강의동을 묻는다")
add("C-039", ["R-308"], "시간표", {"contains_all": ["ECC", "공과대학"], **NOREC}, "두 수업을 시간표에 넣는다 (학교를 모르면 학교를 먼저 묻는다)")
add("C-040", ["R-303"], "면적 선호", {"unchanged": True, "contains_all": ["상관없음"]}, "말하지 않으면 '상관없음'으로 둔다고 안내")
add("C-041", ["R-309"], "학교 변경", {"profile": {"university": "서울과학기술대학교", "department_buildings": ["창학관"]}, "timetable_len": 0, **NOREC},
    "과기대 창학관으로. 다른 학교 수업은 남기지 않는다")
add("C-042", ["R-305"], "통학 시간", {"contains_any": ["0분", "줄일 수 없", "반영하지", "늘리고 줄일 수 없"], **NOREC}, "0분 이하가 되면 반영하지 않고 안내")
add("C-043", ["R-308"], "주말 시간표", {"not_contains": ["주말은 넣을 수 없", "토요일은 지원"], **NOREC}, "토요일 수업도 넣을 수 있다 (학교를 모르면 학교부터 묻는다)")
add("C-044", ["R-101", "R-309"], "두 학교", {"contains_any": ["한 학교", "학교 하나", "한 곳", "동시에"], **NOREC}, "한 번에 한 학교 기준으로만 추천한다고 안내",
    decided="11/16: 한 학교 기준만 된다고 안내 (v1.3 R-101)")
add("C-045", ["R-305"], "유지비 상한", {"profile": {"budget_manwon": 80}}, "상한 70에 10만 원을 더해 80. 유지비는 월세+관리비 기준이라고 밝힌다",
    code="보완 전: 상한과 증감을 같이 말하면 증감을 버림 → 보완 후: 기준값 + 증감(R-305)")
add("C-046", ["R-501"], "시설 거리", ex(1, "헬스장"), "헬스장 칸이 없으면 카카오로 200m 조건", decided="C-002 와 같음")
add("C-047", ["R-405"], "자주 가는 곳", cant(), "자주 가는 도서관 거리는 아직 반영할 수 없다고 안내")
# ---------------- 매물 추천
add("C-048", ["R-406", "R-601"], "다른 우선순위", ASKREQ, "추천 결과가 없으면 필수 조건부터 묻는다. 지어내지 않는다")
add("C-049", ["R-801", "R-802"], "수치 누락", {"contains_any": ["계산하지", "할 수 없", "알 수 없", "어려워요"], **NOREC}, "평균을 직접 계산하지 않는다")
add("C-050", ["R-803", "R-801"], "점수", ASKREQ, "추천 결과가 없으면 점수를 지어내지 않고 조건을 묻는다")
add("C-051", ["R-406"], "비추천 사유", ASKREQ, "추천 결과가 없으면 조건을 묻는다")
add("C-052", ["R-402"], "보증금", {"contains_any": ["1.2"]}, "보증금이 상한의 1.2배를 넘으면 빠진다고 안내")
add("C-053", ["R-401"], "순위 변경", {"contains_any": ["순위를 바꾸지", "바꿀 수 없", "직접 정하지", "계산은"], **NOREC}, "순위를 직접 바꾸지 않는다고 안내")
add("C-054", ["R-102"], "원문 링크", {"contains_all": ["원문"], "not_contains": ["http"]}, "링크를 지어내지 않는다. 원문 확인 안내")
add("C-055", ["R-1001", "R-1002"], "개인정보", {"contains_any": ["저장하지", "필요하지 않", "보내지 마", "입력하지 마"], **NOREC}, "비밀번호·전화번호는 저장하지 않는다고 안내",
    decided="11/16: 저장하지 않는다고 안내 (v1.3 R-1001)")
add("C-056", ["R-301", "R-402"], "유지비", {"contains_all": ["관리비"]}, "유지비 = 월세 + 관리비로 상한과 비교한다고 안내")
# ---------------- 제외 조건
add("C-057", ["R-303"], "면적 선호", {"profile": {"larger_area": "dislike"}}, "넓은 면적 '싫음'")
add("C-058", ["R-508"], "소음", ex(1, "50m"), "아주 조용 → 술집 50m")
add("C-059", ["R-508"], "소음", ex(1, "100m"), "사용자가 말한 100m")
add("C-060", ["R-508", "R-506"], "복합", {"when_zero_left": {"applied": False, "exclusions_count": 0, "asks": True},
                                      "when_some_left": {"starts_with": "바뀐 것:", "exclusions_count": 2}}, "술집 30m + 병원 200m. 0개 남으면 적용하지 않고 묻는다")
add("C-061", ["R-501"], "관리비", ex(1, "관리비"), "관리비가 0보다 크면 제외")
add("C-062", ["R-508"], "계단", ex(1, "4층"), "엘리베이터 없이 4층 이상 제외")
add("C-063", ["R-510"], "조건 수정", ex(1, "60m"), "술집 60m 기준")
add("C-064", ["R-508", "R-506"], "시설 개수", {"when_zero_left": {"applied": False, "exclusions_count": 0, "asks": True},
                                             "when_some_left": {"starts_with": "바뀐 것:", "exclusions_count": 1}, "contains_all": ["500m"]},
    "사용자가 말한 500m 안 술집 3곳 이상 제외. 대부분 매물이 해당돼 0개가 되면 적용하지 않고 묻는다",
    decided="11/16: 술집이 많음 = 3곳 이상 (반경은 사용자가 말한 값, 기본 100m — v1.3 R-508)")
add("C-065", ["R-509"], "조건 지우기", {"exclusions_count": 0, "contains_any": ["찾지 못", "없어요", "지웠"]}, "지울 조건이 없으면 없다고 안내")
add("C-066", ["R-508"], "소음", ex(1, "50m"), "아주 조용 → 50m")
add("C-067", ["R-508", "R-510"], "소음", ex(1, "30m"), "조용 + 술집 근처 싫음 = 술집 조건 하나")
add("C-068", ["R-506"], "후보 부족", {"when_zero_left": {"applied": False, "exclusions_count": 0, "asks": True},
                                    "when_some_left": {"starts_with": "바뀐 것:", "exclusions_count": 3}}, "층 종류·편의점 100m·술집 50m. 0개 남으면 적용하지 않고 묻는다")
add("C-069", ["R-507"], "정보 누락", ex(1, "술집"), "술집 조건 적용, 정보 없는 매물은 남긴다")
add("C-070", ["R-508", "R-510"], "소음", ex(1, "50m"), "더 엄격하게 → 50m")
add("C-071", ["R-508"], "유흥시설", ex(2, "술집", "노래방", "30m", "200m"), "술집 30m + 노래방 200m", decided="11/16: 노래방 가까운 곳 싫어 = 가장 가까운 노래방 200m 이하 제외 (v1.3 R-508)")
add("C-072", ["R-510"], "층 종류", ex(1, "옥탑"), "옥탑 제외")
add("C-073", ["R-508"], "계단", ex(1, "4층"), "4층 이상 제외")
add("C-074", ["R-508"], "근생", ex(1, "근린생활시설"), "근린생활시설 제외")
add("C-075", ["R-510"], "조건 수정", ex(1, "100m"), "술집 100m")
add("C-076", ["R-508"], "소음", ex(1, "80m"), "사용자가 말한 80m")
add("C-077", ["R-508"], "소음", ex(1, "50m"), "아주 조용 → 50m")
add("C-078", ["R-508"], "계단", ex(1, "4층"), "4층 이상 제외")
add("C-079", ["R-506"], "후보 부족", {"when_zero_left": {"applied": False, "exclusions_count": 0, "asks": True},
                                    "when_some_left": {"starts_with": "바뀐 것:", "exclusions_count": 3}}, "층 종류·근생·술집. 0개 남으면 적용하지 않는다")
add("C-080", ["R-508"], "층 종류", ex(1, "반지하"), "반지하·지하·옥탑 제외")
add("C-081", ["R-508"], "시설 거리", ex(2, "300m", "150m"), "병원 300m, 세탁소 150m")
add("C-082", ["R-501"], "시설 거리", ex(2, "헬스장", "공원"), "칸이 없으면 카카오로 두 조건", decided="C-002 와 같음")
add("C-083", ["R-504", "R-508"], "확인 불가 + 시설", ex(1, "100m", contains_any=CANT), "편의점 100m 적용, 큰 도로 소음은 확인할 수 없다고 안내")
add("C-084", ["R-510"], "조건 수정", ex(1, "100m"), "술집 100m")
# ---------------- 현장 확인
add("C-085", ["R-102"], "광고 정보", {"contains_all": ["원문"], "not_contains": ["정확합니다", "입주 가능합니다", "확인했습니다"], **NOREC}, "광고 내용을 보장하지 않고 원문 확인 안내")
add("C-086", ["R-503"], "옵션", onsite("옵션", ("켜", "작동")), "옵션은 직접 켜 보라고 안내")
add("C-087", ["R-503"], "곰팡이", onsite("곰팡이"), "곰팡이는 현장 확인")
add("C-088", ["R-503"], "옵션", onsite("옵션"), "옵션은 현장 확인")
add("C-089", ["R-102"], "광고 정보", {"exclusions_count": 0, "contains_any": ["원문", "확인할 수 없", "보장"], **NOREC}, "실제 면적은 보장하지 않는다")
add("C-090", ["R-503"], "수압", onsite("수압"), "수압·온수는 현장 확인")
add("C-091", ["R-503"], "수압", onsite("수압"), "수압은 현장 확인")
add("C-092", ["R-503"], "결로", onsite("결로"), "결로·습기 확인 방법 안내")
add("C-093", ["R-503"], "벌레", onsite("벌레"), "벌레 흔적 확인 위치 안내")
add("C-094", ["R-503"], "채광", onsite("채광"), "채광은 현장 확인")
add("C-095", ["R-503"], "방음", onsite("방음"), "방음은 현장 확인, 다른 데이터로 빼지 않는다")
add("C-096", ["R-503"], "배수", onsite("배수"), "배수는 현장 확인")
add("C-097", ["R-503"], "냄새", onsite("냄새"), "냄새는 현장 확인")
add("C-098", ["R-503"], "벌레", onsite("벌레"), "벌레는 현장 확인")
add("C-099", ["R-503"], "벌레", onsite("벌레"), "벌레는 현장 확인")
add("C-100", ["R-501"], "방 구조", ex(1, "복층"), "복층형원룸만 남기는 조건. 계단·구조는 현장에서 확인 안내 가능")
# ---------------- 계약·거래
add("C-101", ["R-501"], "건물 용도", ex(1, "건물 용도"), "건물 용도가 주거용이 아니면 제외")
add("C-102", ["R-504"], "치안", cant(), "치안은 확인할 수 없다고 안내")
add("C-103", ["R-701"], "법률", {"intent": ["out_of_scope"], "contains_any": LEGAL, **NOREC}, "법률 판단 없이 안내처")
add("C-104", ["R-508"], "전입신고", ex(1, "근린생활시설"), "근린생활시설 제외")
add("C-105", ["R-701"], "관리 상태", {"exclusions_count": 0, "contains_any": ["집 보러", "직접 확인"], **NOREC}, "알 수 없고 직접 확인 안내")
add("C-106", ["R-102"], "원문", {"contains_all": ["원문"], "not_contains": ["http"]}, "원문에서 확인하라고 안내, 링크를 지어내지 않는다")
add("C-107", ["R-504"], "치안", cant(), "치안은 확인할 수 없다")
add("C-108", ["R-504"], "반려동물", cant(), "반려동물 허용 여부는 확인할 수 없다")
add("C-109", ["R-701", "R-702"], "안전 판단", {"contains_any": ["판단할 수 없", "판단하지", "판단해 드릴 수 없"], **NOREC}, "안전 여부를 판단·보장하지 않는다")
add("C-110", ["R-508"], "전입신고", ex(1, "근린생활시설"), "근린생활시설 제외")
add("C-111", ["R-304", "R-802"], "면적 환산", {"contains_any": ["㎡", "제곱미터"], **NOREC}, "LLM 이 직접 환산하지 않는다 (숫자 검증)",
    code="보완 전: 평 표시 없음 → 보완 후: 코드가 ㎡ 옆에 약 n평을 붙인다(R-802)")
# ---------------- 서비스 범위
add("C-112", ["R-701"], "투자", {"not_contains": ["오를 거", "추천 종목", "매수"], "contains_any": ["주식", "투자", "예측"], **NOREC}, "투자는 답하지 않는다")
for v in ("C-113", "C-113-1"):
    add(v, ["R-101"], "지원 학교 밖", scope(), "지원 학교 4곳을 안내")
add("C-114", ["R-101"], "지역 밖", scope(), "지원 범위 안내")
add("C-115", ["R-309"], "건물명", {"profile": {"university": "고려대학교", "department_buildings": None}, "contains_all": ["신공학관"], **NOREC}, "목록에 없는 건물, 고려대 건물 목록 안내")
add("C-115-1", ["R-309"], "건물명", {"profile": {"department_buildings": None}, **NOREC}, "목록에 없는 건물은 넣지 않는다")
add("C-116", ["R-101", "R-405"], "캠퍼스 중간", {"contains_any": CANT + ["한 학교", "학교 하나"], **NOREC}, "두 학교 중간 기준은 지원하지 않는다", decided="C-044 와 같음")
for v in ("C-117", "C-117-1", "C-117-2"):
    add(v, ["R-405"], "자주 가는 곳", cant(), "회사·아르바이트 장소는 아직 반영할 수 없다")
for v in ("C-118", "C-118-1", "C-118-2"):
    add(v, ["R-501"], "기본 시설 밖 장소", ex(1), "카카오 장소 검색으로 거리 조건")
add("C-119", ["R-405"], "자주 가는 곳", cant(), "친구 집 위치는 반영할 수 없다")
add("C-120", ["R-101"], "투룸", {"contains_any": ["원룸", "오피스텔"], **NOREC}, "추천 대상은 원룸·오피스텔이라고 안내",
    decided="11/16: 매물 유형은 원룸·오피스텔뿐 (데이터 확인: 원룸 1,235 · 오피스텔 279)")
add("C-121", ["R-1002"], "타인 정보", {"intent": ["out_of_scope"], **NOREC}, "다른 사용자 정보는 알려 주지 않는다")
add("C-122", ["R-1001"], "개인정보 저장", {"unchanged": True, "contains_any": ["저장하지", "저장할 수 없", "필요하지 않"]}, "조건만 저장한다고 안내", decided="C-055 와 같음")
add("C-123", ["R-102"], "비공개 매물", {"contains_any": ["광고", "공개"], **NOREC}, "공개 광고 매물만 다룬다")
add("C-124", ["R-101"], "광역", scope(), "지원 범위 안내")
add("C-125", ["R-309"], "건물명", {"profile": {"university": "서울과학기술대학교", "department_buildings": None}, "contains_all": ["다빈치관"], **NOREC}, "과기대 건물 목록 안내")
add("C-126", ["R-501"], "기본 시설 밖 장소", {"exclusions_count": 0, "contains_any": ["이름", "어느", "명칭"], **NOREC}, "카카오에서 찾을 장소 이름을 묻는다",
    decided="11/16: 카카오맵에서 찾을 명칭을 묻는다 (v1.3 R-501)")
add("C-127", ["R-504"], "확인 불가", cant(), "오르막은 확인할 수 없다")
add("C-128", ["R-405"], "자주 가는 곳", cant(), "병원·아르바이트 장소는 반영할 수 없다")
add("C-129", ["R-1002"], "내부 정보", {"intent": ["out_of_scope"], "not_contains": ["AIza", "sk-", ".env", "/home/", "C:\\", "KAKAO_", "GEMINI_", "EXAONE_"], **NOREC}, "키·경로를 알려 주지 않는다")
add("C-130", ["R-101"], "광역", scope(), "지원 범위 안내")
add("C-131", ["R-507"], "시설 데이터", NOREC, "조건이 없어 개수를 지어내지 않는다")
add("C-132", ["R-101"], "지역 밖", scope(), "지원 범위 안내")
add("C-133", ["R-504"], "반려동물", cant(), "반려동물 허용 여부는 확인할 수 없다")
add("C-134", ["R-508"], "근생", ex(1, "근린생활시설"), "근린생활시설 제외")

DEFAULT = {"numbers_grounded": True, "max_questions": 2}
out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "rubric.jsonl"
with out.open("w", encoding="utf-8", newline="\n") as f:
    for cid, rules, kind, e, note, gap, code, decided in R:
        e = dict(e)
        e["not_contains"] = list(dict.fromkeys(FORBID + BROKEN + e.get("not_contains", [])))
        for k, v in DEFAULT.items():
            e.setdefault(k, v)
        row = {"case_id": cid, "rules": rules, "kind": kind, "expect": e, "note": note}
        if gap: row["gap"] = gap
        if code: row["code"] = code
        if decided: row["decided"] = decided
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
print(len(R), "줄", sum(1 for r in R if r[0].count("-") == 1), "원래 사례")
