# -*- coding: utf-8 -*-
"""Offline tests for RPC_FTVCheck.py. Fabricated data only, no RPC member data.

    python3 first-time-visitor-email/test_rpc_ftvcheck.py

Proves: Python 2-safe imports/syntax, read-only SQL, same filters as the email,
each warning fires on the right row, no-campus people are surfaced, prayer text
never appears. Cannot prove: the SQL runs live in TouchPoint (see the SQL test).
"""
import ast
import contextlib
import io
import os
import re
import sys
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "RPC_FTVCheck.py")
EMAIL = os.path.join(HERE, "FirstTimeVisitorEmail.py")
FAILS = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def person(pid, name, campus=10, fam=None, age=8, by=2018, gender=1, addr="1 Main St", pos=30, **kw):
    base = dict(PeopleId=pid, Name=name, FamilyId=fam or pid, CampusId=campus,
                CampusName={10: "Central", 11: "Parker Square"}.get(campus, "Online"),
                Age=age, BirthYear=by, GenderId=gender, PrimaryAddress=addr, PrimaryCity="Plano",
                PositionInFamilyId=pos, Created="12/6", Grade=None, HeadId=900 + pid, HeadName="Head %d" % pid,
                CheckedIn=1, AnyAttend=1, InVolunteerOrg=0, HasAdult=1, HasFtvTask=0, Spouse=None,
                TaskNoteId=5000 + pid)
    base.update(kw)
    return SimpleNamespace(**base)


CARDS = [
    person(1, "Kris Couple", fam=50, age=40, by=1985, pos=10, Spouse="Julie"),
    person(2, "Julie Couple", fam=50, age=39, by=1986, pos=20, Spouse="Kris"),
    person(3, "Nocampus Card", campus=None, age=30, by=1995, pos=10),
    person(4, "Noaddr Card", campus=11, age=30, by=1995, pos=10, addr=None, gender=0),
]
CM = [
    person(10, "Kid Fine", fam=60),
    person(11, "Kid Volunteer", fam=61, age=16, by=2010, InVolunteerOrg=1),
    person(12, "Kid Registered", fam=62, CheckedIn=0, AnyAttend=0),
    person(13, "Adult Only", fam=63, age=35, by=1990, pos=10),
    person(14, "Kid Nobday", fam=64, by=None, HasAdult=0),
    person(15, "Kid Online", fam=65, campus=99),
]
SM = [
    person(20, "Student Fine", age=14, by=2012, Grade="9th"),
    person(21, "Student Carded", age=14, by=2012, HasFtvTask=1),
    person(22, "Student Adult", age=22, by=2004, pos=10, InVolunteerOrg=1),
]
PRAYER = [SimpleNamespace(TaskNoteId=7001, PeopleId=30, Name="Pray Er", CampusId=10, CampusName="Central",
                          Description="SECRET PRAYER TEXT")]


class FakeQ(object):
    def __init__(self):
        self.calls = []

    def QuerySql(self, sql):
        self.calls.append(sql)
        if "FTVCHECK:cards" in sql:
            return list(CARDS)
        if "FTVCHECK:prayer" in sql:
            return list(PRAYER)
        if "FTVCHECK:new" in sql:
            return list(CM) if "pd.ProgId = 1111" in sql else list(SM)
        raise AssertionError("unexpected SQL")


def run():
    q = FakeQ()
    model = SimpleNamespace(UserPeopleId=1, CmsHost="https://example.test", Data=SimpleNamespace())
    ns = {"__name__": "ftvcheck", "model": model, "q": q}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(open(SCRIPT).read(), SCRIPT, "exec"), ns)
    return ns, q, buf.getvalue()


def row_of(out, name):
    m = re.search(r"<tr[^>]*>(?:(?!</tr>).)*%s(?:(?!</tr>).)*</tr>" % re.escape(name), out)
    return m.group(0) if m else ""


def main():
    src = open(SCRIPT).read()
    tree = ast.parse(src)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module.split(".")[0])
    check("imports limited to Python 2-safe modules", imports <= {"re", "json", "datetime"})
    py3_only = (ast.JoinedStr, ast.Nonlocal, ast.AsyncFunctionDef, ast.YieldFrom, ast.NamedExpr, ast.AnnAssign)
    check("no Python 3-only syntax", not any(isinstance(n, py3_only) for n in ast.walk(tree)))
    check("gated to the same role as the email", src.startswith("#roles=ManageTouchpoints"))

    ns, q, out = run()
    sql = " ".join(q.calls).upper()
    check("SQL is read-only", not re.search(r"\b(UPDATE|DELETE|INSERT|DROP|MERGE|ALTER|TRUNCATE|EXEC)\b", sql))
    check("never sends email", "model.Email" not in src)
    check("four queries (cards, CM, SM, prayer)", len(q.calls) == 4)

    email = open(EMAIL).read()
    check("lookback matches the email's 5 days", "dateadd(dd, -5, getdate())" in email and ns["LOOKBACK_DAYS"] == 5)
    check("same FTV and prayer keywords as the email",
          "KeywordId = 35" in email and "KeywordId in (30, 32)" in email and "KeywordId = 35" in q.calls[0]
          and "KeywordId in (30, 32)" in q.calls[0])
    check("same program org join as the email", "pd.ProgId = 1111" in q.calls[1] and "pd.ProgId = 1109" in q.calls[2])

    check("page renders", out.strip().endswith("</html>") and "<title>FTV Check</title>" in out)
    check("links to email preview, not send", "/PyScript/FirstTimeVisitorEmail?mode=review" in out and "mode=send" not in out)
    check("person links use CmsHost", 'href="https://example.test/Person2/10"' in out)

    check("no-campus card surfaced", "won't appear in the email" in out and "No campus set" in row_of(out, "Nocampus Card"))
    check("other-campus kid surfaced", "Campus is Online" in row_of(out, "Kid Online"))
    check("surfaced count", "2 people won't appear" in out)  # Nocampus Card, Kid Online
    check("couple noted on both rows", "Couple: 2 cards" in row_of(out, "Kris Couple") and "Couple: 2 cards" in row_of(out, "Julie Couple"))
    check("missing address and gender", "No address" in row_of(out, "Noaddr Card") and "No gender" in row_of(out, "Noaddr Card"))
    check("volunteer warning", "CM volunteer group" in row_of(out, "Kid Volunteer"))
    check("registered-only warning", "Enrolled only, never checked in" in row_of(out, "Kid Registered"))
    check("checked-in kid has no warnings", 'chip warn' not in row_of(out, "Kid Fine") and 'chip gap' not in row_of(out, "Kid Fine"))
    check("family with no new child flagged", "No new child in this family" in out)
    check("missing birthdate and parent", "No birthdate" in row_of(out, "Kid Nobday") and "No parent on file" in row_of(out, "Kid Nobday"))
    check("carded student moved to Connect Cards", "Student Carded" not in out and "1 student also had an FTV card" in out)
    check("adult in SM list flagged", "Adult (age 22)" in row_of(out, "Student Adult") and "SM volunteer group" in row_of(out, "Student Adult"))
    check("prayer names shown, text hidden", "Pray Er" in out and "SECRET PRAYER TEXT" not in out)
    check("dropped status present when someone is dropped", "Nobody is being dropped" not in out)

    if FAILS:
        print("\n%d FAILED" % len(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
