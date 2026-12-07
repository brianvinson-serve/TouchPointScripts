#roles=ManageTouchpoints
# RPC_FTVCheck -- read-only check page for the weekly FTV email.
#
# Open this BEFORE sending FirstTimeVisitorEmail. It runs the same rules as the
# email (same 5-day window, same keywords, same CM/SM program orgs) and shows:
#   * why each person is on the list (FTV card, checked in, enrolled only...)
#   * warnings on rows that are probably wrong (volunteer as a "new kid",
#     enrolled but never checked in, adult in the student list, missing info)
#   * people the email will DROP because their record has no campus
# Every name links to the record, so fixes happen in TouchPoint and the email
# picks them up. This page sends nothing and changes nothing.
#
# Deploy: Admin > Advanced > Special Content > Python Scripts > +New,
#         name RPC_FTVCheck, paste. Open at /PyScript/RPC_FTVCheck
# Same role as the email script (ManageTouchpoints), so whoever can send the
# email can open this page. Prayer request text is never shown here.
#
# Python 2 / IronPython: no f-strings, no html module, plain loops only.

import datetime

# ---------------------------------------------------------------- config
SCRIPT_NAME = "RPC_FTVCheck"
EMAIL_SCRIPT = "FirstTimeVisitorEmail"
LOOKBACK_DAYS = 5                       # must match dateadd(dd, -5, ...) in the email
CAMPUSES = ((10, "Central"), (11, "Parker Square"))
CM_PROGRAM = 1111
SM_PROGRAM = 1109
FTV_KEYWORD = 35
PRAYER_KEYWORDS = "30, 32"
VOLUNTEER_ORG_TYPE = 207
ADULT_AGE = 18

MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")

# ---------------------------------------------------------------- SQL
# Same filters as FirstTimeVisitorEmail.py, minus the campus filter, so this
# page can also show who the email drops. Read-only SELECTs.

SQL_CARDS = """
-- FTVCHECK:cards
select tn.TaskNoteId, a.PeopleId, a.FamilyId, a.Name, a.CampusId,
       c.Description CampusName, a.Age, a.BirthYear, a.GenderId,
       a.PrimaryAddress, a.PositionInFamilyId, sp.PreferredName Spouse
from dbo.TaskNote tn
    join dbo.People a on a.PeopleId = tn.AboutPersonId
    left join dbo.People sp on sp.PeopleId = a.SpouseId
    left join lookup.Campus c on c.Id = a.CampusId
where tn.CreatedDate > dateadd(dd, -%(days)d, getdate())
    and exists (select null from dbo.TaskNoteKeyword where TaskNoteId = tn.TaskNoteId and KeywordId = %(ftv)d)
    and not exists (select null from dbo.TaskNoteKeyword where TaskNoteId = tn.TaskNoteId and KeywordId in (%(prayer)s))
    and tn.IsNote = 0
order by a.FamilyId, a.PositionInFamilyId, tn.TaskNoteId
"""

SQL_NEW = """
-- FTVCHECK:new
;with ProgOrgs as (
    select distinct do.OrgId, o.OrganizationTypeId
    from dbo.DivOrg do
        join dbo.ProgDiv pd on pd.DivId = do.DivId
        join dbo.Organizations o on o.OrganizationId = do.OrgId
    where pd.ProgId = %(prog)d
)
select p.PeopleId, p.FamilyId, p.Name, p.CampusId, c.Description CampusName,
       p.Age, p.BirthYear, p.GenderId, p.PrimaryAddress, p.PrimaryCity,
       p.PositionInFamilyId, format(p.CreatedDate, 'M/d') Created,
       g.Description Grade, h.PeopleId HeadId, h.Name HeadName,
       case when exists (select null from dbo.Attend at join ProgOrgs po on po.OrgId = at.OrganizationId
                         where at.PeopleId = p.PeopleId and at.AttendanceFlag = 1) then 1 else 0 end CheckedIn,
       case when exists (select null from dbo.Attend at join ProgOrgs po on po.OrgId = at.OrganizationId
                         where at.PeopleId = p.PeopleId) then 1 else 0 end AnyAttend,
       case when exists (select null from ProgOrgs po
                         where po.OrganizationTypeId = %(volorg)d
                           and (exists (select null from dbo.Attend at where at.PeopleId = p.PeopleId and at.OrganizationId = po.OrgId)
                             or exists (select null from dbo.OrganizationMembers om where om.PeopleId = p.PeopleId and om.OrganizationId = po.OrgId)))
            then 1 else 0 end InVolunteerOrg,
       case when exists (select null from dbo.People ad
                         where ad.FamilyId = p.FamilyId and ad.PositionInFamilyId in (10, 20)) then 1 else 0 end HasAdult,
       case when exists (select null from dbo.TaskNote tn
                         where tn.AboutPersonId = p.PeopleId and tn.IsNote = 0
                           and tn.CreatedDate > dateadd(dd, -%(days)d, getdate())
                           and exists (select null from dbo.TaskNoteKeyword k where k.TaskNoteId = tn.TaskNoteId and k.KeywordId = %(ftv)d))
            then 1 else 0 end HasFtvTask
from dbo.People p
    left join lookup.Campus c on c.Id = p.CampusId
    left join dbo.Families f on f.FamilyId = p.FamilyId
    left join dbo.People h on h.PeopleId = f.HeadOfHouseholdId
    left join lookup.GradeLevel g on g.Id = p.GradeLevelId
where p.CreatedDate > dateadd(dd, -%(days)d, getdate())
    and ( exists (select null from dbo.Attend at join ProgOrgs po on po.OrgId = at.OrganizationId where at.PeopleId = p.PeopleId)
       or exists (select null from dbo.OrganizationMembers om join ProgOrgs po on po.OrgId = om.OrganizationId where om.PeopleId = p.PeopleId) )
order by p.FamilyId, p.PositionInFamilyId, p.Name
"""

SQL_PRAYER = """
-- FTVCHECK:prayer
select tn.TaskNoteId, a.PeopleId, a.Name, a.CampusId, c.Description CampusName
from dbo.TaskNote tn
    join dbo.People a on a.PeopleId = tn.AboutPersonId
    left join lookup.Campus c on c.Id = a.CampusId
where tn.CreatedDate > dateadd(dd, -%(days)d, getdate())
    and exists (select null from dbo.TaskNoteKeyword where TaskNoteId = tn.TaskNoteId and KeywordId in (%(prayer)s))
order by a.Name, tn.TaskNoteId
"""


def params(prog=0):
    return {"days": LOOKBACK_DAYS, "ftv": FTV_KEYWORD, "prayer": PRAYER_KEYWORDS,
            "prog": prog, "volorg": VOLUNTEER_ORG_TYPE}


# ---------------------------------------------------------------- helpers

def unicode_text(s):
    try:
        return unicode(s)  # noqa: F821 (Python 2 / IronPython)
    except NameError:
        return str(s)


def esc(s):
    if s is None:
        return ""
    return (unicode_text(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def to_int(v, default=None):
    try:
        return int(str(v).strip())
    except Exception:
        return default


def nice_date(d):
    return "%s %d" % (MONTHS[d.month - 1], d.day)


def plural(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else (many or one + "s"))


def campus_key(cid):
    cid = to_int(cid)
    for k, _ in CAMPUSES:
        if cid == k:
            return k
    return None


def host():
    return (getattr(model, "CmsHost", "") or "").rstrip("/")


def person_link(pid, name):
    return '<a href="%s/Person2/%d" target="_blank">%s</a>' % (host(), to_int(pid, 0), esc(name))


def chip(kind, text):
    return '<span class="chip %s">%s</span>' % (kind, esc(text))


def missing_info(r, child=False):
    """Data-entry gaps. These can only be fixed on the record."""
    out = []
    if r.BirthYear is None:
        out.append("No birthdate")
    if not to_int(r.GenderId, 0):
        out.append("No gender")
    if not (unicode_text(r.PrimaryAddress or "")).strip():
        out.append("No address")
    if child and not to_int(getattr(r, "HasAdult", 1), 1):
        out.append("No parent on file")
    return out


def ministry_reason(r):
    if to_int(r.CheckedIn, 0):
        return chip("why", "Checked in")
    if to_int(r.AnyAttend, 0):
        return chip("warn", "On a roll, never marked present")
    return chip("warn", "Enrolled only, never checked in")


def ministry_warnings(r, label):
    out = []
    if to_int(r.InVolunteerOrg, 0):
        out.append("In a %s volunteer group, probably not a new kid" % label)
    if to_int(r.Age, 0) >= ADULT_AGE:
        out.append("Adult (age %d)" % to_int(r.Age, 0))
    return out


def warn_html(warns, gaps):
    s = "".join(chip("warn", w) for w in warns)
    s += "".join(chip("gap", g) for g in gaps)
    return s


# ---------------------------------------------------------------- build

def load():
    cards = list(q.QuerySql(SQL_CARDS % params()))
    cm = list(q.QuerySql(SQL_NEW % params(CM_PROGRAM)))
    sm = list(q.QuerySql(SQL_NEW % params(SM_PROGRAM)))
    prayer = list(q.QuerySql(SQL_PRAYER % params()))
    return cards, cm, sm, prayer


def dropped_people(cards, cm, sm, prayer):
    seen = {}
    rows = []
    for section, data in (("Connect Card", cards), ("Children's Ministry", cm),
                          ("Student Ministry", sm), ("Prayer Request", prayer)):
        for r in data:
            if campus_key(r.CampusId) is not None:
                continue
            if section == "Student Ministry" and to_int(r.HasFtvTask, 0):
                continue
            key = (section, r.PeopleId)
            if key in seen:
                continue
            seen[key] = 1
            where = "No campus set" if r.CampusId is None else "Campus is %s" % (r.CampusName or r.CampusId)
            rows.append((r, section, where))
    return rows


def section_cards(rows):
    if not rows:
        return '<p class="muted">No connect cards this week.</p>', 0
    per_family = {}
    for r in rows:
        per_family[r.FamilyId] = per_family.get(r.FamilyId, 0) + 1
    flagged = 0
    out = ['<table><tr><th>Name</th><th>Why it\'s here</th><th>Check</th></tr>']
    for r in rows:
        warns = []
        if per_family.get(r.FamilyId, 0) > 1:
            warns.append("Couple: %d cards for this family, both print" % per_family[r.FamilyId])
        gaps = missing_info(r)
        if warns or gaps:
            flagged += 1
        spouse = (" <span class=\"muted\">(spouse %s)</span>" % esc(r.Spouse)) if r.Spouse else ""
        out.append("<tr><td>%s%s</td><td>%s</td><td>%s</td></tr>" % (
            person_link(r.PeopleId, r.Name), spouse, chip("why", "FTV card"), warn_html(warns, gaps)))
    out.append("</table>")
    return "".join(out), flagged


def section_cm(rows):
    if not rows:
        return '<p class="muted">No new Children\'s Ministry records this week.</p>', 0
    families = []
    by_fam = {}
    for r in rows:
        if r.FamilyId not in by_fam:
            by_fam[r.FamilyId] = []
            families.append(r.FamilyId)
        by_fam[r.FamilyId].append(r)
    flagged = 0
    out = ['<table><tr><th>Family / person</th><th>Why it\'s here</th><th>Check</th></tr>']
    for fid in families:
        members = by_fam[fid]
        head = members[0]
        kids = [m for m in members if to_int(m.PositionInFamilyId, 0) in (30, 40)]
        fam_note = ""
        if not kids:
            fam_note = chip("warn", "No new child in this family. An adult was added, so the email shows 'added:' with nothing after it")
            flagged += 1
        head_html = person_link(head.HeadId, head.HeadName) if head.HeadId else "<i>no head of household</i>"
        out.append('<tr class="fam"><td colspan="2"><b>%s</b>%s</td><td>%s</td></tr>' % (
            head_html, (" <span class=\"muted\">%s</span>" % esc(head.PrimaryCity)) if head.PrimaryCity else "", fam_note))
        for m in members:
            child = to_int(m.PositionInFamilyId, 0) in (30, 40)
            warns = ministry_warnings(m, "CM")
            gaps = missing_info(m, child=child)
            if warns or gaps or not to_int(m.CheckedIn, 0):
                flagged += 1
            role = "" if child else ' <span class="muted">(adult in family, not listed as a child)</span>'
            out.append('<tr><td class="ind">%s%s <span class="muted">added %s</span></td><td>%s</td><td>%s</td></tr>' % (
                person_link(m.PeopleId, m.Name), role, esc(m.Created), ministry_reason(m), warn_html(warns, gaps)))
    out.append("</table>")
    return "".join(out), flagged


def section_sm(rows):
    shown = [r for r in rows if not to_int(r.HasFtvTask, 0)]
    moved = len(rows) - len(shown)
    note = ""
    if moved:
        note = '<p class="muted">%s also had an FTV card this week, so the email lists them under Connect Cards instead.</p>' % plural(moved, "student")
    if not shown:
        return note + '<p class="muted">No new Student Ministry records this week.</p>', 0
    flagged = 0
    out = [note, '<table><tr><th>Student</th><th>Why it\'s here</th><th>Check</th></tr>']
    for r in shown:
        warns = ministry_warnings(r, "SM")
        gaps = missing_info(r, child=to_int(r.PositionInFamilyId, 0) in (30, 40))
        if not to_int(r.HasAdult, 0) and "No parent on file" not in gaps:
            gaps.append("No parent on file")
        if warns or gaps or not to_int(r.CheckedIn, 0):
            flagged += 1
        grade = (' <span class="muted">%s</span>' % esc(r.Grade)) if r.Grade else ""
        out.append("<tr><td>%s%s <span class=\"muted\">added %s</span></td><td>%s</td><td>%s</td></tr>" % (
            person_link(r.PeopleId, r.Name), grade, esc(r.Created), ministry_reason(r), warn_html(warns, gaps)))
    out.append("</table>")
    return "".join(out), flagged


def section_prayer(rows):
    if not rows:
        return '<p class="muted">No prayer requests this week.</p>'
    names = ", ".join(person_link(r.PeopleId, r.Name) for r in rows)
    return '<p>%s. <span class="muted">Request text stays in the email only.</span></p><p>%s</p>' % (
        plural(len(rows), "request"), names)


def render(cards, cm, sm, prayer):
    today = datetime.datetime.now()
    since = today - datetime.timedelta(days=LOOKBACK_DAYS)
    out = []
    out.append("<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
               "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
               "<title>FTV Check</title><style>%s</style></head><body><div class=\"wrap\">" % CSS)
    out.append('<header><h1>FTV Check</h1><p>Everything the FTV email will pull, with the reason each '
               'person is on it, before you send. Covers cards and new records from %s &ndash; %s.</p>'
               '<p class="btns"><a class="btn" href="/PyScript/%s">Reload after fixes</a> '
               '<a class="btn y" href="/PyScript/%s?mode=review" target="_blank">Open the email preview</a></p>'
               '</header>' % (nice_date(since), nice_date(today), SCRIPT_NAME, EMAIL_SCRIPT))

    out.append('<div class="card"><h2>How to use this</h2><ol>'
               '<li>Look at anything with a <span class="chip warn">yellow</span> or '
               '<span class="chip gap">gray</span> note.</li>'
               '<li>Click the name, fix the record in TouchPoint, then reload this page.</li>'
               '<li>When it looks right, open the email preview and send from there like always.</li></ol>'
               '<p class="muted">This page sends nothing and changes nothing. Yellow notes are guesses that '
               'need a person to decide. Gray notes are missing info on the record.</p></div>')

    dropped = dropped_people(cards, cm, sm, prayer)
    if dropped:
        out.append('<div class="card alert"><h2>%s won\'t appear in the email</h2>'
                   '<p>The email only lists Central and Parker Square records. Set a campus on these and '
                   'reload.</p><table><tr><th>Name</th><th>Would be under</th><th>Problem</th></tr>'
                   % plural(len(dropped), "person", "people"))
        for r, section, where in dropped:
            out.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                person_link(r.PeopleId, r.Name), esc(section), chip("warn", where)))
        out.append("</table></div>")
    else:
        out.append('<div class="card ok"><b>Nobody is being dropped.</b> '
                   '<span class="muted">Every card and new record this week has Central or Parker Square set.</span></div>')

    for cid, cname in CAMPUSES:
        c_cards = [r for r in cards if campus_key(r.CampusId) == cid]
        c_cm = [r for r in cm if campus_key(r.CampusId) == cid]
        c_sm = [r for r in sm if campus_key(r.CampusId) == cid]
        c_pr = [r for r in prayer if campus_key(r.CampusId) == cid]
        cards_html, f1 = section_cards(c_cards)
        cm_html, f2 = section_cm(c_cm)
        sm_html, f3 = section_sm(c_sm)
        flagged = f1 + f2 + f3
        sm_count = len([r for r in c_sm if not to_int(r.HasFtvTask, 0)])
        cm_fams = len(set(r.FamilyId for r in c_cm))
        out.append('<div class="card"><h2>%s</h2><div class="tiles">' % esc(cname))
        out.append(tile(len(c_cards), "connect cards"))
        out.append(tile(cm_fams, "CM families"))
        out.append(tile(sm_count, "SM students"))
        out.append(tile(len(c_pr), "prayer requests"))
        out.append(tile(flagged, "rows to look at", flagged > 0))
        out.append("</div>")
        out.append("<h3>Connect Cards</h3>" + cards_html)
        out.append("<h3>Children's Ministry</h3>" + cm_html)
        out.append("<h3>Student Ministry</h3>" + sm_html)
        out.append("<h3>Prayer Requests</h3>" + section_prayer(c_pr))
        out.append("</div>")

    out.append('<div class="card"><h2>What the notes mean</h2><table>'
               '<tr><td>%s</td><td>They checked in to a CM or SM class or group. This is the normal case.</td></tr>'
               '<tr><td>%s</td><td>They\'re on a CM or SM roll but have never been marked present. Often an '
               'event registration. Decide whether they belong in this week\'s email.</td></tr>'
               '<tr><td>%s</td><td>They\'re in a volunteer group for that ministry. Usually a new volunteer, '
               'not a new kid or student.</td></tr>'
               '<tr><td>%s</td><td>Two connect cards for one family. Both print in the email, primary adult first.</td></tr>'
               '<tr><td>%s</td><td>Missing on the record. Fix it in TouchPoint and the email picks it up.</td></tr>'
               '</table></div>' % (chip("why", "Checked in"), chip("warn", "Enrolled only, never checked in"),
                                   chip("warn", "In a CM volunteer group"), chip("warn", "Couple"),
                                   chip("gap", "No birthdate")))
    out.append('<p class="muted">Same rules as %s: cards tagged FTV (not prayer), and new records added in the '
               'last %d days with a Children\'s or Student Ministry roll or check-in.</p>' % (EMAIL_SCRIPT, LOOKBACK_DAYS))
    out.append("</div></body></html>")
    return "".join(out)


def tile(n, label, hl=False):
    return '<div class="tile%s"><div class="big">%d</div><div class="lbl">%s</div></div>' % (
        " hl" if hl else "", n, esc(label))


CSS = """
body { margin: 0; background: #F4F6F8; color: #1d2733;
       font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 15px; line-height: 1.5; }
.wrap { max-width: 980px; margin: 0 auto; padding: 24px 16px 60px; }
header { background: #0C2340; color: #fff; border-radius: 10px; padding: 22px 26px; margin-bottom: 22px; }
header h1 { font-family: "Bebas Neue", Impact, sans-serif; font-weight: normal; letter-spacing: .5px;
            font-size: 34px; margin: 0; }
header p { margin: 6px 0 0; color: #D1D3D4; }
.btns { margin-top: 14px !important; }
a.btn { display: inline-block; background: #183D5F; color: #fff; text-decoration: none; border-radius: 6px;
        padding: 6px 14px; margin: 4px 8px 0 0; font-size: 14px; }
a.btn.y { background: #FFD242; color: #0C2340; font-weight: bold; }
.card { background: #fff; border-radius: 10px; padding: 20px 24px; margin-bottom: 18px; border: 1px solid #e2e6ea; }
.card.alert { border: 2px solid #FFD242; background: #FFFBEB; }
.card.ok { background: #EAF3FA; border-color: #76C2E3; }
h2 { font-family: Montserrat, Arial, sans-serif; font-size: 19px; color: #0C2340; margin: 0 0 10px; }
h3 { font-size: 15px; color: #183D5F; margin: 20px 0 6px; border-bottom: 2px solid #D1D3D4; padding-bottom: 2px; }
.tiles { display: flex; flex-wrap: wrap; gap: 10px; margin: 8px 0 4px; }
.tile { flex: 1 1 120px; background: #F4F6F8; border-radius: 8px; padding: 10px 12px; }
.tile.hl { background: #FFF6D6; border: 1px solid #FFD242; }
.big { font-size: 26px; font-weight: bold; color: #0C2340; line-height: 1.1; }
.lbl { font-size: 13px; color: #4a5866; }
table { border-collapse: collapse; width: 100%; margin: 6px 0; font-size: 14px; }
th, td { padding: 6px 8px; border-bottom: 1px solid #e2e6ea; text-align: left; vertical-align: top; }
th { background: #F4F6F8; color: #183D5F; font-weight: 600; }
tr.fam td { background: #F8FAFC; }
td.ind { padding-left: 24px; }
.chip { display: inline-block; font-size: 12px; padding: 1px 8px; border-radius: 10px; margin: 1px 4px 1px 0; }
.chip.why { background: #EAF3FA; color: #183D5F; border: 1px solid #76C2E3; }
.chip.warn { background: #FFD242; color: #0C2340; }
.chip.gap { background: #D1D3D4; color: #1d2733; }
a { color: #1D6A94; }
.muted { color: #6b7783; font-size: 13px; }
"""


def main():
    try:
        model.Title = "FTV Check"
    except Exception:
        pass
    cards, cm, sm, prayer = load()
    return render(cards, cm, sm, prayer)


print(main())
