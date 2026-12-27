"""`uv run vimarsha`: run the member site and look after its courses and members."""

from __future__ import annotations

import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from . import server, store


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="vimarsha", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("serve", help="run the site on this machine")
    p.add_argument("--port", type=int, default=8793)
    p = sub.add_parser("import", help="add or update courses from a JSON file (one course, or a list)")
    p.add_argument("file", type=Path)
    sub.add_parser("demo", help="add made-up courses to try the site with")
    p = sub.add_parser("add-member", help="add a member and print their one-time sign-in link")
    p.add_argument("name")
    p.add_argument("email")
    p = sub.add_parser("invite", help="a new one-time link for a member who forgot their password")
    p.add_argument("email")
    for cmd, about in (("grant", "open something to a member"), ("revoke", "take it back")):
        p = sub.add_parser(cmd, help=about)
        p.add_argument("email")
        p.add_argument("what", help="plan, initiate or course:<slug>")
        if cmd == "grant":
            p.add_argument("--days", type=int, help="ends after this many days")
    a = ap.parse_args(argv)
    store.init()
    try:
        if a.cmd == "serve":
            server.serve(a.port)
        elif a.cmd in ("import", "demo"):
            raw = a.file.read_text(encoding="utf-8") if a.cmd == "import" else (files("vimarsha") / "demo.json").read_text(encoding="utf-8")
            found = json.loads(raw)
            found = found if isinstance(found, list) else [found]
            for c in found:
                store.courses.check(c)                        # all of them, before any is stored
            for c in found:
                store.put_course(c)
                print(f"{c['slug']}: {len(store.courses.steps(c))} lessons")
        elif a.cmd in ("add-member", "invite"):
            code = store.add_member(a.name, a.email) if a.cmd == "add-member" else store.invite(a.email)
            print(f"Their link, good once, for {store.INVITE_DAYS} days: <the site's address>/invite#{code}")
        elif a.cmd == "grant":
            store.grant(a.email, a.what, a.days)
        elif a.cmd == "revoke":
            store.revoke(a.email, a.what)
    except (ValueError, OSError) as e:
        sys.exit(f"vimarsha: {e}")
