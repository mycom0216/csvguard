"""이슈/리포트 모델과 마크다운·JSON 렌더링."""
from __future__ import annotations
import json
from collections import Counter
from dataclasses import dataclass, field, asdict

SEV_ORDER = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}

RULES = {
    "CV001": ("HIGH", "스키마의 컬럼이 CSV에 없음"),
    "CV002": ("LOW", "스키마에 없는 컬럼"),
    "CV003": ("HIGH", "행 길이(열 수) 불일치"),
    "CV004": ("HIGH", "타입 오류"),
    "CV005": ("HIGH", "빈 값 금지(nullable=false) 위반"),
    "CV006": ("MEDIUM", "범위/길이 위반"),
    "CV007": ("MEDIUM", "정규식 불일치"),
    "CV008": ("MEDIUM", "허용 값(enum) 위반"),
    "CV009": ("HIGH", "중복 키"),
    "CV010": ("HIGH", "인코딩 문제(BOM은 LOW, 깨진 문자는 HIGH)"),
    "CV011": ("MEDIUM", "pii 표시 없는 개인정보 의심 값"),
    "CV012": ("HIGH", "헤더 컬럼명 중복"),
}


@dataclass
class Issue:
    rule: str
    severity: str
    line: int
    column: str | None
    message: str
    value: str | None = None


@dataclass
class Report:
    file: str
    rows: int
    issues: list[Issue] = field(default_factory=list)

    def max_severity(self) -> int:
        return max((SEV_ORDER[i.severity] for i in self.issues), default=0)

    # 보고서 표시용 이슈 개수는 제한할 수 있지만 전체 건수와 유형별 통계까지 잘라서는 안 된다. 상세 목록과 전체 집계를 별도로 만들어 이를 구분한다.
    def to_dict(self, max_errors: int | None = None) -> dict:
        shown = self.issues if max_errors is None else self.issues[:max_errors]
        return {
            "file": self.file,
            "rows": self.rows,
            "total_issues": len(self.issues),
            "shown": len(shown),
            "truncated": len(shown) < len(self.issues),
            "by_severity": dict(Counter(i.severity for i in self.issues)),
            "by_rule": dict(sorted(Counter(i.rule for i in self.issues).items())),
            "issues": [asdict(i) for i in shown],
        }


def render_json(report: Report, max_errors: int | None = None) -> str:
    return json.dumps(report.to_dict(max_errors), ensure_ascii=False, indent=2)


def _cell(text) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ")


def render_md(report: Report, max_errors: int | None = None) -> str:
    d = report.to_dict(max_errors)
    sev = d["by_severity"]
    out = [f"# CsvGuard 리포트: {report.file}", "",
           f"- 검사한 데이터 행: {d['rows']}",
           f"- 총 이슈: {d['total_issues']} (HIGH {sev.get('HIGH', 0)} / "
           f"MEDIUM {sev.get('MEDIUM', 0)} / LOW {sev.get('LOW', 0)})"]
    if d["truncated"]:
        out.append(f"- 표시 {d['shown']}건, 나머지 {d['total_issues'] - d['shown']}건은 --max-errors로 생략됨")
    if not d["total_issues"]:
        return "\n".join(out + ["", "이슈 없음 ✅", ""])
    out += ["", "## 규칙별 요약", "", "| 규칙 | 설명 | 건수 |", "|---|---|---|"]
    for rule, n in d["by_rule"].items():
        out.append(f"| {rule} | {_cell(RULES[rule][1])} | {n} |")
    out += ["", "## 이슈", "", "| 줄 | 컬럼 | 규칙 | 심각도 | 내용 |", "|---|---|---|---|---|"]
    for i in d["issues"]:
        out.append(f"| {i['line']} | {_cell(i['column'])} | {i['rule']} | {i['severity']} | {_cell(i['message'])} |")
    return "\n".join(out) + "\n"
