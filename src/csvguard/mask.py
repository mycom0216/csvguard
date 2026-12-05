"""개인정보 마스킹. 리포트에 값을 쓰기 전에 반드시 이 모듈을 거친다."""
from __future__ import annotations
import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 한국식 전화번호 (010-1234-5678, 02-123-4567, +82 10 1234 5678 등)
PHONE = re.compile(r"(?:\+?82[- ]?)?0\d{1,2}[- ]?\d{3,4}[- ]?\d{4}")
MAX_LEN = 40


def mask_email(v: str) -> str:
    local = v.split("@", 1)[0]
    return local[:1] + "***@***"


def mask_phone(v: str) -> str:
    digits = re.sub(r"\D", "", v)
    return "***-****-" + digits[-2:]


def is_email(v: str) -> bool:
    return EMAIL.fullmatch(v) is not None


def is_phone(v: str) -> bool:
    return PHONE.fullmatch(v) is not None


# 컬럼이 pii로 선언되면 패턴에 맞지 않는 값도 그대로 출력하지 않는다. 그 외 컬럼에서도 이메일·전화번호로 보이는 값을 별도로 찾아 보고서 노출을 줄인다.
def mask_value(value: str | None, pii: bool = False) -> str:
    """pii=True(스키마에 개인정보 표시)면 전부 가리고, 아니어도 이메일/전화 패턴은 가린다."""
    if value is None:
        return ""
    if pii:
        return f"[MASKED len={len(value)}]"
    v = EMAIL.sub(lambda m: mask_email(m.group()), value)
    v = PHONE.sub(lambda m: mask_phone(m.group()), v)
    return v if len(v) <= MAX_LEN else v[:MAX_LEN] + "…"
