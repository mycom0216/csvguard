"""검증 스키마(JSON) 로딩과 자체 검증."""
from __future__ import annotations
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

TYPES = ("int", "float", "date", "enum", "string")


class SchemaError(ValueError):
    pass


@dataclass
class Column:
    name: str
    type: str = "string"
    nullable: bool = False
    pii: bool = False
    unique: bool = False
    pattern: re.Pattern | None = None
    values: tuple = ()
    min: object = None
    max: object = None
    min_length: int | None = None
    max_length: int | None = None
    date_format: str = "%Y-%m-%d"


@dataclass
class Schema:
    columns: list[Column]
    unique_together: list[tuple[str, ...]] = field(default_factory=list)


# 스키마 경곗값도 데이터와 호환되는 타입으로 먼저 변환한다. 특히 날짜는 문자열 순서가 아니라 지정한 포맷으로 파싱한 날짜끼리 비교한다.
def _bound(col_name: str, kind: str, raw, date_format: str):
    try:
        if kind == "int":
            return int(raw)
        if kind == "float":
            return float(raw)
        return datetime.strptime(str(raw), date_format)
    except (ValueError, TypeError) as e:
        raise SchemaError(f"컬럼 '{col_name}'의 min/max 값 '{raw}'을(를) {kind}로 읽을 수 없음") from e


# 원본 JSON에서 컬럼 규칙 모델을 만든다. CSV 행을 읽기 전 이름 중복, 자료형, 범위 옵션과 복합키 컬럼 참조를 미리 검사한다.
def parse_schema(data: dict) -> Schema:
    cols_raw = data.get("columns") if isinstance(data, dict) else None
    if not isinstance(cols_raw, list) or not cols_raw:
        raise SchemaError("'columns'는 비어 있지 않은 리스트여야 합니다")
    cols: list[Column] = []
    seen: set[str] = set()
    for c in cols_raw:
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"]:
            raise SchemaError("각 컬럼에는 문자열 'name'이 필요합니다")
        name = c["name"]
        if name in seen:
            raise SchemaError(f"컬럼명 중복: {name}")
        seen.add(name)
        kind = c.get("type", "string")
        if kind not in TYPES:
            raise SchemaError(f"컬럼 '{name}': 지원하지 않는 type '{kind}' (허용: {', '.join(TYPES)})")
        col = Column(name=name, type=kind,
                     nullable=bool(c.get("nullable", False)),
                     pii=bool(c.get("pii", False)),
                     unique=bool(c.get("unique", False)),
                     date_format=c.get("format", "%Y-%m-%d"))
        if kind == "enum":
            vals = c.get("values")
            if not isinstance(vals, list) or not vals:
                raise SchemaError(f"컬럼 '{name}': enum에는 'values' 리스트가 필요합니다")
            col.values = tuple(str(v) for v in vals)
        if "pattern" in c:
            try:
                col.pattern = re.compile(c["pattern"])
            except (re.error, TypeError) as e:
                raise SchemaError(f"컬럼 '{name}': 정규식 오류 - {e}") from e
        for key in ("min", "max"):
            if key in c:
                if kind not in ("int", "float", "date"):
                    raise SchemaError(f"컬럼 '{name}': {kind} 타입에는 {key}를 쓸 수 없음 (min_length/max_length 사용)")
                setattr(col, key, _bound(name, kind, c[key], col.date_format))
        for key in ("min_length", "max_length"):
            if key in c:
                if not isinstance(c[key], int) or c[key] < 0:
                    raise SchemaError(f"컬럼 '{name}': {key}는 0 이상의 정수여야 합니다")
                setattr(col, key, c[key])
        # 타입 변환을 마친 값끼리 비교한다. 경계가 같으면 그 값만 허용하는 유효한 범위다.
        if col.min is not None and col.max is not None and col.min > col.max:
            raise SchemaError(f"컬럼 '{name}': min은 max보다 클 수 없습니다")
        if (col.min_length is not None and col.max_length is not None
                and col.min_length > col.max_length):
            raise SchemaError(f"컬럼 '{name}': min_length는 max_length보다 클 수 없습니다")
        cols.append(col)
    together: list[tuple[str, ...]] = []
    for grp in data.get("unique_together", []):
        if not isinstance(grp, list) or len(grp) < 2 or any(g not in seen for g in grp):
            raise SchemaError(f"unique_together 항목이 잘못됨(스키마 컬럼 2개 이상 필요): {grp}")
        together.append(tuple(grp))
    return Schema(cols, together)


def load_schema(path: str | Path) -> Schema:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise SchemaError(f"스키마 JSON 파싱 실패: {e}") from e
    return parse_schema(data)
