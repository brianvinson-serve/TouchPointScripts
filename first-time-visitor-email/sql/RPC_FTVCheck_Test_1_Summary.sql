-- RPC_FTVCheck_Test_1_Summary
-- READ-ONLY. Counts only, no names, no task text.
-- Deploy: Admin > Advanced > Special Content > SQL Scripts > +New, paste, Run.
--
-- Before building the FTV Check page, this measures how often each proposed
-- warning would fire, using the SAME rules as FirstTimeVisitorEmail.py.
-- Two windows: 5 days (what this week's email sees) and 35 days (enough weeks
-- to tell a real pattern from one odd Sunday).
--
-- Sections:
--   Connect Cards  FTV task (keyword 35), not prayer-tagged (30/32), IsNote = 0
--   CM New         new People record with any CM (Program 1111) Attend or membership row
--   SM New         same for SM (Program 1109), minus anyone with an FTV task
--   Prayer         keyword 30/32 tasks
-- CampusBucket shows Central (10), Parker Square (11), or the case the email
-- silently drops: no campus / another campus.
--
-- Warning columns (people counts within that row):
--   CheckedIn      has an Attend row with AttendanceFlag = 1 in the ministry
--   AttendRowOnly  has Attend rows in the ministry but none marked present
--   MemberOnly     enrolled in a ministry group, no Attend row at all
--                  (likely "registered for an event, hasn't come yet")
--   InVolunteerOrg attended or enrolled in a ministry org with OrgType 207
--   Adult          Age 18+ (an adult pulled in as a "new kid/student")
--   NoBirthYear / NoGender / NoAddress  missing on the People record
--   NoParent       child (position 30/40) with no adult (10/20) in the family
--   CoupleDup      connect-card row whose family has 2+ cards in the window

;WITH Windows AS (
    SELECT d.Days, DATEADD(DAY, -d.Days, GETDATE()) AS Since
    FROM (VALUES (5), (35)) d(Days)
),
ProgOrgs AS (   -- same org set the email uses (DivOrg -> ProgDiv)
    SELECT DISTINCT pd.ProgId, do.OrgId, o.OrganizationTypeId
    FROM dbo.DivOrg do
    JOIN dbo.ProgDiv pd ON pd.DivId = do.DivId
    JOIN dbo.Organizations o ON o.OrganizationId = do.OrgId
    WHERE pd.ProgId IN (1111, 1109)
),
Cards AS (
    SELECT w.Days, tn.TaskNoteId, tn.AboutPersonId AS PeopleId, a.FamilyId
    FROM Windows w
    JOIN dbo.TaskNote tn ON tn.CreatedDate > w.Since
    JOIN dbo.People a ON a.PeopleId = tn.AboutPersonId
    WHERE tn.IsNote = 0
      AND EXISTS (SELECT 1 FROM dbo.TaskNoteKeyword k WHERE k.TaskNoteId = tn.TaskNoteId AND k.KeywordId = 35)
      AND NOT EXISTS (SELECT 1 FROM dbo.TaskNoteKeyword k WHERE k.TaskNoteId = tn.TaskNoteId AND k.KeywordId IN (30, 32))
),
CardFamilies AS (
    SELECT Days, FamilyId, COUNT(*) AS Cards FROM Cards GROUP BY Days, FamilyId
),
Prayer AS (
    SELECT w.Days, tn.TaskNoteId, tn.AboutPersonId AS PeopleId
    FROM Windows w
    JOIN dbo.TaskNote tn ON tn.CreatedDate > w.Since
    WHERE EXISTS (SELECT 1 FROM dbo.TaskNoteKeyword k WHERE k.TaskNoteId = tn.TaskNoteId AND k.KeywordId IN (30, 32))
),
NewPeople AS (
    SELECT w.Days, mp.Ministry, mp.ProgId, p.PeopleId
    FROM Windows w
    CROSS APPLY (VALUES ('CM New', 1111), ('SM New', 1109)) mp(Ministry, ProgId)
    JOIN dbo.People p ON p.CreatedDate > w.Since
    WHERE (EXISTS (SELECT 1 FROM dbo.Attend at JOIN ProgOrgs po ON po.OrgId = at.OrganizationId AND po.ProgId = mp.ProgId
                   WHERE at.PeopleId = p.PeopleId)
        OR EXISTS (SELECT 1 FROM dbo.OrganizationMembers om JOIN ProgOrgs po ON po.OrgId = om.OrganizationId AND po.ProgId = mp.ProgId
                   WHERE om.PeopleId = p.PeopleId))
      AND NOT (mp.ProgId = 1109 AND EXISTS (
              SELECT 1 FROM dbo.TaskNote tn
              WHERE tn.AboutPersonId = p.PeopleId AND tn.CreatedDate > w.Since AND tn.IsNote = 0
                AND EXISTS (SELECT 1 FROM dbo.TaskNoteKeyword k WHERE k.TaskNoteId = tn.TaskNoteId AND k.KeywordId = 35)))
),
AllRows AS (
    SELECT Days, 'Connect Cards' AS Section, PeopleId, NULL AS ProgId, TaskNoteId, FamilyId FROM Cards
    UNION ALL
    SELECT Days, Ministry, PeopleId, ProgId, NULL, NULL FROM NewPeople
    UNION ALL
    SELECT Days, 'Prayer', PeopleId, NULL, TaskNoteId, NULL FROM Prayer
),
Flagged AS (
    SELECT r.Days, r.Section, r.PeopleId, r.TaskNoteId,
           CASE WHEN p.CampusId = 10 THEN '1 Central'
                WHEN p.CampusId = 11 THEN '2 Parker Square'
                WHEN p.CampusId IS NULL THEN '3 NO CAMPUS (dropped)'
                ELSE '4 Other campus (dropped)' END AS CampusBucket,
           CASE WHEN r.ProgId IS NOT NULL AND EXISTS (
                    SELECT 1 FROM dbo.Attend at JOIN ProgOrgs po ON po.OrgId = at.OrganizationId AND po.ProgId = r.ProgId
                    WHERE at.PeopleId = r.PeopleId AND at.AttendanceFlag = 1) THEN 1 ELSE 0 END AS CheckedIn,
           CASE WHEN r.ProgId IS NOT NULL AND EXISTS (
                    SELECT 1 FROM dbo.Attend at JOIN ProgOrgs po ON po.OrgId = at.OrganizationId AND po.ProgId = r.ProgId
                    WHERE at.PeopleId = r.PeopleId) THEN 1 ELSE 0 END AS AnyAttendRow,
           CASE WHEN r.ProgId IS NOT NULL AND EXISTS (
                    SELECT 1 FROM ProgOrgs po
                    WHERE po.ProgId = r.ProgId AND po.OrganizationTypeId = 207
                      AND (EXISTS (SELECT 1 FROM dbo.Attend at WHERE at.PeopleId = r.PeopleId AND at.OrganizationId = po.OrgId)
                        OR EXISTS (SELECT 1 FROM dbo.OrganizationMembers om WHERE om.PeopleId = r.PeopleId AND om.OrganizationId = po.OrgId)))
                THEN 1 ELSE 0 END AS InVolunteerOrg,
           CASE WHEN p.Age >= 18 THEN 1 ELSE 0 END AS Adult,
           CASE WHEN p.BirthYear IS NULL THEN 1 ELSE 0 END AS NoBirthYear,
           CASE WHEN ISNULL(p.GenderId, 0) = 0 THEN 1 ELSE 0 END AS NoGender,
           CASE WHEN LTRIM(RTRIM(ISNULL(p.PrimaryAddress, ''))) = '' THEN 1 ELSE 0 END AS NoAddress,
           CASE WHEN p.PositionInFamilyId IN (30, 40) AND NOT EXISTS (
                    SELECT 1 FROM dbo.People ad WHERE ad.FamilyId = p.FamilyId AND ad.PositionInFamilyId IN (10, 20))
                THEN 1 ELSE 0 END AS NoParent,
           CASE WHEN r.Section = 'Connect Cards' AND EXISTS (
                    SELECT 1 FROM CardFamilies cf WHERE cf.Days = r.Days AND cf.FamilyId = r.FamilyId AND cf.Cards > 1)
                THEN 1 ELSE 0 END AS CoupleDup
    FROM AllRows r
    JOIN dbo.People p ON p.PeopleId = r.PeopleId
)
SELECT Days AS WindowDays, Section, CampusBucket,
       COUNT(*)                                        AS Rows,
       COUNT(DISTINCT PeopleId)                        AS People,
       SUM(CheckedIn)                                  AS CheckedIn,
       SUM(CASE WHEN AnyAttendRow = 1 AND CheckedIn = 0 THEN 1 ELSE 0 END) AS AttendRowOnly,
       SUM(CASE WHEN Section IN ('CM New', 'SM New') AND AnyAttendRow = 0 THEN 1 ELSE 0 END) AS MemberOnly,
       SUM(InVolunteerOrg)                             AS InVolunteerOrg,
       SUM(Adult)                                      AS Adult,
       SUM(NoBirthYear)                                AS NoBirthYear,
       SUM(NoGender)                                   AS NoGender,
       SUM(NoAddress)                                  AS NoAddress,
       SUM(NoParent)                                   AS NoParent,
       SUM(CoupleDup)                                  AS CoupleDup
FROM Flagged
GROUP BY Days, Section, CampusBucket
ORDER BY Days, Section, CampusBucket;
