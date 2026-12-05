from __future__ import annotations
import argparse
import sys

from .report import SEV_ORDER, render_json, render_md
from .schema import load_schema
from .validator import validate_file


def _positive(s: str) -> int:
    n = int(s)
    if n < 1:
        raise argparse.ArgumentTypeError("1 이상이어야 합니다")
    return n


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="csvguard")
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="CSV를 스키마로 검증")
    v.add_argument("csv")
    v.add_argument("--schema", required=True)
    v.add_argument("--format", choices=("md", "json"), default="md")
    v.add_argument("--fail-on", choices=("low", "medium", "high"))
    v.add_argument("--max-errors", type=_positive, default=100)
    args = p.parse_args(argv)

    try:
        report = validate_file(args.csv, load_schema(args.schema))
    except (OSError, ValueError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    render = render_json if args.format == "json" else render_md
    print(render(report, args.max_errors))
    # 검증 리포트 출력과 파이프라인 반환 코드를 분리한다. 지정한 심각도 이상의 이슈가 있을 때만 검사 실패로 종료한다.
    if args.fail_on and report.max_severity() >= SEV_ORDER[args.fail_on.upper()]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
