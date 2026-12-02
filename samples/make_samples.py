"""샘플 CSV 3개를 바이트 단위로 생성한다(BOM, 잘못된 바이트 포함). 모든 값은 가짜 데이터다.

사용: python samples/make_samples.py
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent

USERS = (
    "id,name,email,phone,status,joined\n"
    "1,김민준,minjun.kim@example.com,010-0000-0001,active,2026-01-10\n"
    "2,이서연,seoyeon.lee@example.com,010-0000-0002,active,2026-02-14\n"
    "3,박도윤,doyun.park@example.com,,dormant,2026-03-03\n"
    "4,최하은,haeun.choi@example.com,010-0000-0004,closed,2026-04-21\n"
    "5,정지후,jihu.jung@example.com,010-0000-0005,active,2026-05-30\n"
    "6,강서윤,seoyun.kang@example.com,,active,2026-06-18\n"
)

ORDERS = (
    "order_id,customer_id,amount,status,ordered_at,coupon\n"
    "1,101,15000.5,paid,2026-11-01,SAVE-2026\n"
    "2,102,abc,paid,2026-11-02,\n"
    "3,103,-500,cancelled,2026-11-03,SAVE-1\n"
    "3,104,20000,refunded,2026-11-04,\n"
    "5,101,7000,paid,2026-13-01,\n"
    "6,105,,paid,2026-11-06,\n"
    "7,106,9000,pending\n"
    "8,101,15000.5,paid,2026-11-01,SAVE-2026\n"
)

MEMBERS_HEAD = "member_id,nickname,grade,points,contact\n".encode("utf-8")
MEMBERS_ROWS = [
    "1,민준,A,100,minjun.kim@example.com\n".encode("utf-8"),
    "2,서연,B,50,010-0000-0002\n".encode("utf-8"),
    b"3,\xff\xfe\xea\xb9\xa8\xec\xa7\x90,C,10,seoyeon.lee@example.com\n",  # 잘못된 UTF-8 바이트
    "4,도윤,D,-5,doyun.park@example.com\n".encode("utf-8"),
]


def main() -> None:
    (HERE / "users.csv").write_text(USERS, encoding="utf-8", newline="")
    (HERE / "orders_bad.csv").write_text(ORDERS, encoding="utf-8", newline="")
    (HERE / "members_encoding.csv").write_bytes(b"\xef\xbb\xbf" + MEMBERS_HEAD + b"".join(MEMBERS_ROWS))
    print("samples written:", HERE)


if __name__ == "__main__":
    main()
