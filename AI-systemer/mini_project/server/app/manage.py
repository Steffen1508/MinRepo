"""Administration fra kommandolinjen (også inde i containeren via `docker exec`).

  python -m app.manage create-user alice [--rate-limit 60]
  python -m app.manage list-users
  python -m app.manage deactivate alice
  python -m app.manage stats
"""
import argparse

from sqlalchemy import func, select

from .db import ApiRequest, SessionLocal, User, create_user, init_db


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.manage")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("name")
    c.add_argument("--rate-limit", type=int)
    sub.add_parser("list-users")
    d = sub.add_parser("deactivate")
    d.add_argument("name")
    sub.add_parser("stats")
    a = p.parse_args()
    init_db()

    if a.cmd == "create-user":
        print(create_user(a.name, a.rate_limit))
    elif a.cmd == "list-users":
        with SessionLocal() as db:
            for u in db.scalars(select(User)):
                print(f"{u.id:>3}  {u.name:<15} {u.key_prefix}…  limit={u.rate_limit:<5} active={u.is_active}")
    elif a.cmd == "deactivate":
        with SessionLocal() as db:
            u = db.scalar(select(User).where(User.name == a.name))
            if not u:
                raise SystemExit(f"Ingen bruger ved navn {a.name}")
            u.is_active = False
            db.commit()
            print(f"{a.name} deaktiveret")
    elif a.cmd == "stats":
        with SessionLocal() as db:
            rows = db.execute(select(ApiRequest.endpoint, ApiRequest.status_code, func.count(),
                                     func.avg(ApiRequest.latency_ms))
                              .group_by(ApiRequest.endpoint, ApiRequest.status_code)).all()
        print(f"{'endpoint':<26} {'status':>6} {'antal':>6} {'gns. ms':>9}")
        for ep, st, n, avg in rows:
            print(f"{ep:<26} {st:>6} {n:>6} {avg:>9.1f}")


if __name__ == "__main__":
    main()
