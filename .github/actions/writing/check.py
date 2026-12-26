"""PR 본문과 연결된 이슈의 형식·말투·길이를 확인함. 시험: python3 check.py --test"""

import json
import os
import re
import subprocess
import sys

# 이 시각 전에 만든 PR·이슈는 경고만 함(진행 중인 작업을 막지 않으려고).
ENFORCED_FROM = "2026-12-27T00:00:00Z"
# 코드 블록(닫지 않은 것 포함)과 주석
CODE = re.compile(r"^[ \t>*-]*(`{3,}|~{3,}).*?(?:^[ \t>]*\1[`~]*[ \t]*$|\Z)|<!--.*?-->", re.S | re.M)
POLITE = re.compile(r"(니다|니까|세요|십시오|는데요|거든요|지요|[어아해예에네군게돼봐줘가나려여겨켜져쳐워와써커]요|까요|죠)$")
PLAIN = re.compile(r"(?<=[^마보람젠\s])다$")  # "PR마다", "전보다", "람다", "어젠다", "둘 다"는 문장 끝이 아님
MAX_SENTENCE, MAX_BODY = 150, 3000
TITLE = re.compile(r"(feat|fix|infra|docs|test|refactor|chore|style) : \S")
# org 이슈 템플릿 3종(작업, 버그, 계약 변경)의 필수 항목
TEMPLATES = [["작업 목적", "작업 내용", "완료 조건"], ["재현 순서", "기대한 결과", "실제 결과"], ["지금", "바꾸고 싶은 것", "왜"]]


def sentences(body):
    """코드, 인용, 주석, 제목을 뺀 문장."""
    for line in CODE.sub("", re.sub(r"\r\n?", "\n", body)).split("\n"):
        line = line.strip()
        if re.match(r"#|>|\|[\s:|-]+$", line):
            continue
        line = re.sub(r"`[^`]*`|\"[^\"]*\"|“[^”]*”|'[^']*'|‘[^’]*’", "`…`", line)
        for part in re.split(r"(?<=[가-힣)`])[.!?…]+(?=\s|$)|\s*\|\s*", line):
            yield part.strip()


def check(body):
    """(고쳐야 할 문장, 긴 문장, 본문 길이)"""
    bad, long = [], []
    for text in sentences(body):
        end = re.sub(r"\s*\([^()]*\)$|[\s*_~:;,.!?…]+$", "", text)
        if POLITE.search(end) or PLAIN.search(end):
            bad.append(text)
        if len(text) > MAX_SENTENCE:
            long.append(text)
    main = re.split(r"^## (?:체크리스트|셀프 리뷰)", CODE.sub("", body), flags=re.M)[0]
    return bad, long, len(main)


def report(name, created_at, body, problems=()):
    """문제를 출력하고, 막아야 하면 True."""
    enforced = created_at >= ENFORCED_FROM
    bad, long, size = check(body)
    level = "error" if enforced else "warning"
    for text in problems:
        print(f"::{level}::{name}: {text}")
    for text in bad[:10]:
        print(f"::{level}::{name}: 명사형(~함, ~음, 명사)으로 끝내세요: {text[-60:]}")
    if bad:
        print(f"{name}: 에러 원문이나 화면 문구는 코드 블록이나 따옴표로 감싸면 검사하지 않습니다.")
    if len(bad) > 10:
        print(f"{name}: 고칠 문장이 {len(bad) - 10}개 더 있습니다.")
    for text in long[:3]:
        print(f"::warning::{name}: 문장이 깁니다. 나누거나 줄이세요({len(text)}자): {text[:50]}…")
    if size > MAX_BODY:
        print(f"::warning::{name}: 본문이 깁니다({size}자). 결론과 리뷰에 필요한 내용만 남기세요.")
    if (bad or problems) and name != "PR 본문":
        print(f"::{level}::{name}: 이슈를 고친 뒤 이 검사를 Re-run 하세요.")
    return enforced and bool(bad or problems)


def issue_problems(title, body):
    if not TITLE.match(title):
        yield "제목은 '종류 : [영역] 내용' 형식입니다."
    missing = min(([h for h in t if not re.search(rf"^#+ {h}\s*$", body, re.M)] for t in TEMPLATES), key=len)
    if missing:
        yield f"org 이슈 템플릿 항목이 빠졌습니다: {', '.join(missing)}"


def main():
    body = os.environ["BODY"]
    created_at = os.environ["CREATED_AT"]
    failed = report("PR 본문", created_at, body)
    for number in dict.fromkeys(re.findall(r"Closes #(\d+)", re.sub(r"`[^`\n]*`", "", CODE.sub("", body)))):
        out = subprocess.run(["gh", "api", f"repos/{os.environ['REPO']}/issues/{number}"], capture_output=True, text=True)
        if out.returncode:
            failed |= report(f"이슈 #{number}", created_at, "", [f"읽지 못했습니다. 번호를 확인하세요: {out.stderr.strip()[:100]}"])
            continue
        issue = json.loads(out.stdout)
        if "pull_request" in issue:
            failed |= report(f"#{number}", created_at, "", ["이슈가 아니라 PR 번호입니다. 이슈 번호를 적으세요."])
            continue
        text = (issue["body"] or "").replace("\r\n", "\n")
        failed |= report(f"이슈 #{number}", issue["created_at"], text, list(issue_problems(issue["title"], text)))
    return int(failed)


def test():
    ok = ["로그인 API를 추가함", "빈 목록이면 422를 반환함. 테스트 추가", "PR마다 검사", "이전보다", "없음", "`합니다`를 지움",
          '"저장했습니다" 문구를 고침', "- [x] 실행해봄", "FE, BE 둘 다", "| 가 | 나 | 다 |", "회의 어젠다", "‘저장했습니다. 다시 하세요’로 바꿈", "~~~\n합니다\n~~~", "```\n합니다", "````\n```\n합니다\n```\n합니다\n````", "중복을 지우는 람다", "검토 필요", "> 인용합니다", "## 왜 필요합니다", "```\n합니다\n```", "| 화면 | 추가함 |", "| --- | --- |", "검토 필요(#12)"]
    ng = ["추가합니다.", "고쳤어요", "확인해 주세요", "동작이 같다.", "- 막는다", "| 화면 | 바꿨습니다 |", "추가함. 확인했습니다.", "실패합니다(#12)", "**중요합니다**", "봐 주실 수 있을까요?", "- [ ] 실행해봤다", "이게 맞나요", "확인하십시오", "고쳤는데요", "고쳤습니다…", "했어요!!", "```\n코드\n```\n고쳤습니다"]
    for text in ok:
        assert not check(text)[0], text
    for text in ng:
        assert len(check(text)[0]) == 1, text
    assert check("가" * 151)[1] and not check("가" * 150)[1]
    task = "### 작업 목적\n\n가\n\n### 작업 내용\n\n나\n\n### 완료 조건\n\n- [ ] 다"
    assert not list(issue_problems("feat : [be] 로그인", task))
    assert len(list(issue_problems("로그인", "내용"))) == 2
    late, early = ENFORCED_FROM, "2026-12-26T23:59:59Z"
    assert report("시험", late, "합니다") and not report("시험", early, "합니다") and not report("시험", late, "추가함")
    print(f"{len(ok) + len(ng) + 6}가지 모두 통과")


if __name__ == "__main__":
    sys.exit(test() if "--test" in sys.argv else main())
