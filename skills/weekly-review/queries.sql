-- weekly-review queries. Read-only: nothing here writes to jh.db.
-- Run from the person's workspace folder (the one with jh.db, pay/ and profile/):
--   sqlite3 -header -column jh.db < SKILL_DIR/queries.sql
-- (Not `sqlite3 -readonly`: jh.db is in WAL mode and a read-only open fails when nothing else has it open.)
-- Before running: set @fit_bar and @ghost_ceiling below from profile/preferences.toml ([search]).
-- Times are UTC text as jh writes them, so comparisons with date('now', '-N days') are plain string comparisons.
-- Groups with fewer than 5 sent applications: say "too few to judge" in the review, do not rank them.

.parameter init
.parameter set @fit_bar 60
.parameter set @ghost_ceiling 70
PRAGMA query_only = ON;

.print '== 1. Funnel: applications at each stage now'
SELECT stage, COUNT(*) AS applications
FROM applications
GROUP BY stage
ORDER BY applications DESC;

.print '== 2. Funnel: applications that ever reached each stage (from app_stage events)'
-- app_stage summaries read "old -> new" or "old -> new: note" (written by jh app stage).
WITH moves AS (
  SELECT CAST(substr(target, 5) AS INTEGER) AS application_id,
         trim(CASE WHEN instr(summary, ':') > 0
                   THEN substr(summary, instr(summary, ' -> ') + 4, instr(summary, ':') - instr(summary, ' -> ') - 4)
                   ELSE substr(summary, instr(summary, ' -> ') + 4) END) AS stage
  FROM events
  WHERE kind = 'app_stage' AND state = 'logged' AND target LIKE 'app:%' AND instr(summary, ' -> ') > 0
),
reached AS (
  SELECT id AS application_id, stage FROM applications
  UNION
  SELECT application_id, stage FROM moves
)
SELECT stage, COUNT(DISTINCT application_id) AS reached
FROM reached
GROUP BY stage
ORDER BY reached DESC;

.print '== 3. Reply rate by channel, resume variant and first source (applications past preparing)'
-- A reply is an inbound event on the application (jh act log --target app:ID) of a reply kind, or a stage only their answer
-- can bring (jh app stage). What was taken back is not logged any more.
WITH sent AS (
  SELECT a.id, a.channel, a.resume_variant,
         CASE WHEN instr(j.sources, ',') > 0 THEN substr(j.sources, 1, instr(j.sources, ',') - 1) ELSE j.sources END AS first_source
  FROM applications a
  JOIN jobs j ON j.id = a.job_id
  WHERE a.stage <> 'preparing'
),
replied AS (
  SELECT DISTINCT CAST(substr(target, 5) AS INTEGER) AS application_id
  FROM events
  WHERE direction = 'in' AND target LIKE 'app:%'
    AND state = 'logged'
    AND (kind IN ('reply', 'interview_invite', 'assessment', 'offer', 'rejection')
         OR (kind = 'app_stage' AND (summary LIKE '% -> screening%' OR summary LIKE '% -> assessment%' OR summary LIKE '% -> interview%'
                                     OR summary LIKE '% -> offer%' OR summary LIKE '% -> accepted%' OR summary LIKE '% -> rejected%')))
)
SELECT 'channel' AS dimension, COALESCE(s.channel, '(none)') AS value,
       COUNT(*) AS sent, COUNT(r.application_id) AS replied,
       ROUND(1.0 * COUNT(r.application_id) / COUNT(*), 2) AS reply_rate
FROM sent s LEFT JOIN replied r ON r.application_id = s.id
GROUP BY 2
UNION ALL
SELECT 'resume_variant', COALESCE(s.resume_variant, '(none)'),
       COUNT(*), COUNT(r.application_id), ROUND(1.0 * COUNT(r.application_id) / COUNT(*), 2)
FROM sent s LEFT JOIN replied r ON r.application_id = s.id
GROUP BY 2
UNION ALL
SELECT 'first_source', COALESCE(s.first_source, '(none)'),
       COUNT(*), COUNT(r.application_id), ROUND(1.0 * COUNT(r.application_id) / COUNT(*), 2)
FROM sent s LEFT JOIN replied r ON r.application_id = s.id
GROUP BY 2;

.print '== 4. Pay drift: median and range by family, basis and currency, last 90 days vs 91-180 days (pay/observations.jsonl)'
-- One JSON object per line. A missing file gives zero rows, not an error.
-- Compare the two periods only within the same basis (ctc, in_hand, net): figures are not comparable across bases.
WITH obs AS (
  SELECT json_extract(value, '$.role_family') AS family,
         json_extract(value, '$.basis') AS basis,
         json_extract(value, '$.currency') AS currency,
         json_extract(value, '$.figure') AS figure,
         CASE WHEN json_extract(value, '$.date') >= date('now', '-90 days') THEN 'last 90d' ELSE '91-180d' END AS period
  FROM json_each('[' || replace(trim(readfile('pay/observations.jsonl')), char(10), ',') || ']')
  WHERE json_extract(value, '$.date') >= date('now', '-180 days')
),
ranked AS (
  SELECT family, basis, currency, period, figure,
         ROW_NUMBER() OVER (PARTITION BY family, basis, currency, period ORDER BY figure) AS place,
         COUNT(*) OVER (PARTITION BY family, basis, currency, period) AS n
  FROM obs
  WHERE figure IS NOT NULL
)
SELECT family, basis, currency, period, n AS observations,
       MIN(figure) AS lowest,
       AVG(CASE WHEN place IN ((n + 1) / 2, (n + 2) / 2) THEN figure END) AS median,
       MAX(figure) AS highest
FROM ranked
GROUP BY family, basis, currency, period
ORDER BY family, basis, currency, period DESC;

.print '== 5. Source yield: the last run of each source (profile/sources.state.json)'
-- found = jobs the last good run returned; kept = jobs of the last scan that cleared the bar.
SELECT key AS source,
       json_extract(value, '$.found') AS last_found,
       json_extract(value, '$.kept') AS last_kept,
       CASE WHEN json_extract(value, '$.found') > 0
            THEN ROUND(1.0 * json_extract(value, '$.kept') / json_extract(value, '$.found'), 2) END AS yield,
       json_extract(value, '$.runs') AS runs,
       json_extract(value, '$.last_ok') AS last_ok,
       json_extract(value, '$.last_error') AS last_error
FROM json_each(readfile('profile/sources.state.json'))
ORDER BY last_kept DESC;

.print '== 6. Jobs found per week, and how many cleared the bar (not closed)'
SELECT strftime('%Y-W%W', first_seen) AS week,
       COUNT(*) AS new_jobs,
       SUM(CASE WHEN fit >= @fit_bar AND freshness NOT IN ('likely_closed', 'closed') THEN 1 ELSE 0 END) AS cleared_bar
FROM jobs
WHERE first_seen >= date('now', '-56 days')
GROUP BY week
ORDER BY week;

.print '== 7. Freshness of the jobs we are acting on'
SELECT freshness, COUNT(*) AS jobs
FROM jobs
WHERE status IN ('shortlisted', 'applying', 'applied')
GROUP BY freshness;

.print '== 8. Companies not yet target that have 2+ jobs clearing the bar in 30 days (candidates to add)'
-- Consultancies are not excluded: they are labelled in the output (employer_type), per PLAN section 5.
SELECT co.name, co.tier, co.employer_type,
       COUNT(*) AS jobs_above_bar, ROUND(AVG(j.fit), 0) AS avg_fit
FROM jobs j
JOIN companies co ON co.id = j.company_id
WHERE co.tier IN ('discovered', 'watching')
  AND j.fit >= @fit_bar
  AND j.ghost < @ghost_ceiling
  AND j.freshness NOT IN ('likely_closed', 'closed')
  AND j.first_seen >= date('now', '-30 days')
GROUP BY co.id
HAVING COUNT(*) >= 2
ORDER BY jobs_above_bar DESC, avg_fit DESC
LIMIT 5;

.print '== 9. Career layer: which parts of fit cost points on jobs above the bar that we are not pursuing (30 days)'
-- Reasons are stored as {"fit": ["role 30/30: ...", ...], "ghost": [...]}. Each fit reason starts "<part> <points>/<max>:".
SELECT part, COUNT(*) AS reasons, ROUND(AVG(points), 1) AS avg_points
FROM (
  SELECT substr(r.value, 1, instr(r.value, ' ') - 1) AS part,
         CAST(substr(r.value, instr(r.value, ' ') + 1, instr(r.value, '/') - instr(r.value, ' ') - 1) AS REAL) AS points
  FROM jobs j, json_each(json_extract(j.reasons, '$.fit')) r
  WHERE j.fit >= @fit_bar
    AND j.status IN ('new', 'shortlisted')
    AND j.first_seen >= date('now', '-30 days')
    AND r.value LIKE '%/%:%'
    AND r.value NOT LIKE 'excluded:%'
)
GROUP BY part
ORDER BY avg_points;

.print '== 10. Approvals: our proposals and their outcome, last 7 days'
SELECT kind, state, COUNT(*) AS events
FROM events
WHERE direction = 'out' AND substr(created_at, 1, 10) >= date('now', '-7 days')
GROUP BY kind, state
ORDER BY kind, state;

.print '== 11. Freelance: pipeline, realised hourly rate, invoices past due'
SELECT status, COUNT(*) AS gigs, COALESCE(SUM(amount), 0) AS amount
FROM gigs
GROUP BY status;

SELECT currency, ROUND(SUM(amount) / NULLIF(SUM(hours), 0), 0) AS realised_per_hour, COUNT(*) AS paid_gigs
FROM gigs
WHERE status = 'paid' AND hours > 0
GROUP BY currency;

SELECT id, client, invoice_no, amount, currency, due
FROM gigs
WHERE status = 'invoiced' AND due < date('now')
ORDER BY due;

.print '== 12. Labels: the person +1 / -1 labels by employer type and first source (all time; 0 = cleared, not counted)'
SELECT j.label, COALESCE(co.employer_type, '(none)') AS employer_type, COUNT(*) AS jobs, ROUND(AVG(j.fit), 0) AS avg_fit
FROM jobs j
LEFT JOIN companies co ON co.id = j.company_id
WHERE j.label IN (1, -1)
GROUP BY j.label, employer_type
ORDER BY j.label, jobs DESC;

SELECT j.label,
       CASE WHEN instr(j.sources, ',') > 0 THEN substr(j.sources, 1, instr(j.sources, ',') - 1) ELSE j.sources END AS first_source,
       COUNT(*) AS jobs
FROM jobs j
WHERE j.label IN (1, -1)
GROUP BY j.label, first_source
ORDER BY j.label, jobs DESC;
