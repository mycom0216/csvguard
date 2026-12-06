"""CSV 파일을 스키마로 검증한다. 값은 반드시 mask_value를 거쳐 이슈에 기록한다."""
from __future__ import annotations
import csv
import io
import math
from datetime import datetime
from pathlib import Path

from .mask import is_email, is_phone, mask_value
from .report import RULES, Issue, Report
from .schema import Column, Schema

BOM = b"\xef\xbb\xbf"


def _check_cell(col: Column, v: str):
    """(오류 규칙, 메시지, 파싱값) 중 하나를 돌려준다. 오류가 없으면 규칙은 None."""
    parsed = None
    if col.type == "int":
        try:
            parsed = int(v)
        except ValueError:
            return "CV004", "정수가 아님", None
    elif col.type == "float":
        try:
            parsed = float(v)
        except ValueError:
            return "CV004", "실수가 아님", None
        if not math.isfinite(parsed):
            return "CV004", "유한한 실수가 아님(nan/inf)", None
    elif col.type == "date":
        try:
            parsed = datetime.strptime(v, col.date_format)
        except ValueError:
            return "CV004", f"날짜 형식({col.date_format})이 아님", None
    elif col.type == "enum":
        if v not in col.values:
            return "CV008", f"허용 값({', '.join(col.values)})이 아님", None
    return None, "", parsed


def _csv_records(text: str):
    # CSV의 따옴표 안에는 쉼표와 개행도 들어갈 수 있다. 문자열을 쉼표로 바로 잘라서는 안 되며, reader.line_num은 개행을 포함한 레코드의 마지막 물리 줄 번호를 반환한다.
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        for row in reader:
            yield reader.line_num, row
    except csv.Error as err:
        raise ValueError(f"CSV 형식 오류(물리 행 {reader.line_num}): {err}") from err


# CSV의 한 레코드는 인용된 셀의 줄바꿈 때문에 여러 물리 줄에 걸칠 수 있습니다.
# 오류의 줄 번호와 데이터의 레코드 번호가 같은 값이라고 가정하면 안 됩니다.
def validate_file(path: str | Path, schema: Schema) -> Report:
    raw = Path(path).read_bytes()
    if not raw.strip():
        raise ValueError("빈 파일입니다")
    issues: list[Issue] = []

    def add(rule, line, column, message, value=None, severity=None):
        issues.append(Issue(rule, severity or RULES[rule][0], line, column, message, value))

    text = raw.decode("utf-8", errors="replace")
    if raw.startswith(BOM):
        text = text[1:]
        add("CV010", 1, None, "UTF-8 BOM이 있습니다(첫 컬럼명이 오염될 수 있음)", severity="LOW")

    records = _csv_records(text)
    try:
        header_line, header = next(records)
        header = [h.strip() for h in header]
    except StopIteration:
        raise ValueError("헤더가 없습니다") from None
    if any("�" in h for h in header):
        add("CV010", header_line, None, "헤더에 깨진 문자(U+FFFD)가 포함됨 - 인코딩 확인")

    pos: dict[str, int] = {}
    for i, name in enumerate(header):
        if name in pos:
            add("CV012", header_line, name, f"헤더 컬럼명 '{name}'이(가) 중복됨")
        else:
            pos[name] = i
    by_name = {c.name: c for c in schema.columns}
    for c in schema.columns:
        if c.name not in pos:
            add("CV001", header_line, c.name, f"스키마 컬럼 '{c.name}'이(가) CSV 헤더에 없음")
    for name in pos:
        if name not in by_name:
            add("CV002", header_line, name, f"스키마에 없는 컬럼 '{name}'")

    # 헤더에 실제로 있는 컬럼만 값 검증 대상으로 삼는다. 누락 컬럼 문제는 앞에서 한 번 기록했으므로 각 데이터 행에서 같은 문제를 반복하지 않는다.
    present = [c for c in schema.columns if c.name in pos]
    seen_unique: dict[str, dict] = {c.name: {} for c in present if c.unique}
    together = [g for g in schema.unique_together if all(n in pos for n in g)]
    seen_together: list[dict] = [{} for _ in together]
    pii_hits: dict[str, list] = {}
    rows = 0

    for line, row in records:
        if not row:
            continue
        rows += 1
        if any("�" in cell for cell in row):
            add("CV010", line, None, "깨진 문자(U+FFFD)가 포함됨 - 인코딩 확인")
        if len(row) != len(header):
            add("CV003", line, None, f"열 수 {len(row)}개 (헤더는 {len(header)}개)")
            continue

        for c in present:
            v = row[pos[c.name]].strip()
            # 원본은 검증에 사용하고, 이슈에 출력하는 별도 값은 먼저 마스킹한다. 검사 코드에서 값 자체를 예외나 보고서에 넣기 전에도 이 구분을 유지해야 한다.
            mv = mask_value(v, c.pii)
            if v == "":
                if not c.nullable:
                    add("CV005", line, c.name, "빈 값은 허용되지 않음")
                continue
            rule, msg, parsed = _check_cell(c, v)
            if rule:
                add(rule, line, c.name, f"'{mv}': {msg}", mv)
                continue
            if c.min is not None and parsed < c.min or c.max is not None and parsed > c.max:
                add("CV006", line, c.name, f"'{mv}'이(가) 허용 범위 밖 (min={_fmt(c.min)}, max={_fmt(c.max)})", mv)
            if c.min_length is not None and len(v) < c.min_length or \
               c.max_length is not None and len(v) > c.max_length:
                add("CV006", line, c.name,
                    f"길이 {len(v)}이(가) 허용 범위 밖 (min_length={c.min_length}, max_length={c.max_length})", mv)
            if c.pattern is not None and not c.pattern.fullmatch(v):
                add("CV007", line, c.name, f"'{mv}'이(가) 정규식과 맞지 않음", mv)
            if c.unique:
                first = seen_unique[c.name].setdefault(v, line)
                if first != line:
                    add("CV009", line, c.name, f"중복 값 '{mv}' (처음 {first}줄)", mv)

        for g, seen in zip(together, seen_together):
            # 복합키는 문자열을 이어 붙이는 대신 위치가 보존되는 튜플로 비교한다. 구성 값 중 하나라도 비어 있으면 중복 비교에 넣지 않는다.
            key = tuple(row[pos[n]].strip() for n in g)
            if all(key):
                first = seen.setdefault(key, line)
                if first != line:
                    add("CV009", line, "+".join(g), f"복합키({', '.join(g)}) 중복 (처음 {first}줄)")

        for name, i in pos.items():
            col = by_name.get(name)
            if col is not None and col.pii:
                continue
            cell = row[i].strip()
            if cell and (is_email(cell) or is_phone(cell)):
                hit = pii_hits.setdefault(name, [line, 0])
                hit[1] += 1

    for name, (first_line, count) in pii_hits.items():
        add("CV011", first_line, name,
            f"이메일/전화번호 패턴 값 {count}건 발견 - 스키마에 pii 표시가 없음(리포트에서는 마스킹됨)")
    issues.sort(key=lambda i: (i.line, i.rule))
    return Report(Path(path).name, rows, issues)


def _fmt(bound) -> str:
    if bound is None:
        return "-"
    return bound.strftime("%Y-%m-%d") if isinstance(bound, datetime) else str(bound)
