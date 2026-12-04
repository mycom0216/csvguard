# CsvGuard

CSV 데이터 품질 검사기. JSON 스키마로 검증하고, **개인정보는 마스킹해서** 리포트합니다. Python 표준 라이브러리만 사용합니다.

## 실행
```powershell
cd csvguard
$env:PYTHONPATH = "src"
python -m csvguard validate samples/orders_bad.csv --schema samples/orders.schema.json
python -m csvguard validate samples/members_encoding.csv --schema samples/members.schema.json --format json
python -m csvguard validate samples/orders_bad.csv --schema samples/orders.schema.json --fail-on high --max-errors 5
python -I -m unittest discover -s tests
```

## 옵션
| 옵션 | 설명 |
|---|---|
| `--schema` | 검증 스키마 JSON (필수) |
| `--format md\|json` | 출력 형식 (기본 md) |
| `--fail-on low\|medium\|high` | 이 심각도 이상이 있으면 종료 코드 1 |
| `--max-errors N` | 표시할 이슈 수 (기본 100, 총계는 유지) |

종료 코드: 0 통과 / 1 `--fail-on` 기준 이상 이슈 / 2 파일·스키마 오류(닫히지 않은 CSV 인용부호 등 포함)

## 규칙
CV001 컬럼 누락 · CV002 스키마에 없는 컬럼 · CV003 행 길이 불일치 · CV004 타입 오류 · CV005 빈 값 금지 위반 · CV006 범위/길이 · CV007 정규식 · CV008 enum · CV009 중복 키 · CV010 인코딩(BOM LOW, 깨진 문자 HIGH) · CV011 pii 표시 없는 개인정보 의심 값 · CV012 헤더 중복

## 개인정보 마스킹
- 스키마에서 `"pii": true`인 컬럼의 값은 `[MASKED len=N]`으로만 출력됩니다.
- 그 외 값도 이메일(`a***@***`)·한국 전화번호(`***-****-78`) 패턴은 가려서 출력합니다.
- 한계: 정규식 기반이라 다른 종류의 개인정보(주민번호 등)는 `pii: true`로 직접 표시해야 합니다.

## 구조
```
src/csvguard/   schema · validator · mask · report · cli
samples/        가짜 CSV 3개 + 스키마 3개 (make_samples.py로 재생성)
tests/          unittest 34개
docs/           요구사항 분석서·명세서, 개발일정표, 포트폴리오, 순서도, 데이터 정의서
```

## 현재 상태 (샘플 기준)
테스트 34개 통과 · 100,000행 검증 2.51초(합성 데이터, 1회 측정). 알려진 한계는 [포트폴리오](docs/04_포트폴리오.md)에 있습니다.
