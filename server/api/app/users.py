"""Users from the command line, on the box - for a forgotten password (a
known one is changed in Settings > Account):

    docker compose exec api python -m app.users list
    docker compose exec api python -m app.users passwd lubos     # asks twice, shows nothing

A new password signs the user out everywhere.
"""

import argparse
import getpass
import os
import sys

import psycopg
from psycopg.rows import dict_row

from .v2 import auth, queries


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m app.users", description="Users of the dashboard.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="the users and their accounts")
    sub.add_parser("passwd", help="set a user's password").add_argument("username")
    args = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=10) as conn:
        if args.cmd == "list":
            for u in conn.execute("SELECT u.username, a.name AS account, u.password_changed_at, u.last_login_at "
                                  "FROM users u JOIN accounts a ON a.id = u.account_id ORDER BY u.id"):
                print("%s  account=%s  password=%s  last sign-in=%s" % (
                    u["username"], u["account"], "own" if u["password_changed_at"] else "DEFAULT", u["last_login_at"]))
            return 0
        user = conn.execute(queries.load("auth")["user"], {"username": args.username}).fetchone()
        if user is None:
            print("users: no user %r" % args.username, file=sys.stderr)
            return 1
        new = getpass.getpass("New password: ")
        problem = auth.password_problem(new)
        if problem is None and getpass.getpass("Again: ") != new:
            problem = "the two passwords differ"
        if problem:
            print("users: %s" % problem, file=sys.stderr)
            return 1
        conn.execute(queries.load("writes")["password_update"],
                     {"user_id": user["user_id"], "password_hash": auth.hash_password(new), "keep": None})
    print("users: password of %s changed" % user["username"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
