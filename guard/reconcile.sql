-- Inputs use UTC ISO 8601 with second precision. :now is the snapshot cutoff.
WITH targets(target, expected) AS (
    VALUES ('HubSpot', 'customer'), ('ChurnZero', 'active')
),
ranked AS (
    SELECT deal_id, target, version, stage,
           ROW_NUMBER() OVER (
               PARTITION BY deal_id, target
               ORDER BY version DESC, at DESC, seq DESC
           ) AS rn,
           -- Delivery order is independent of business version order.
           FIRST_VALUE(version) OVER (
               PARTITION BY deal_id, target ORDER BY at DESC, seq DESC
           ) AS last_arrival,
           MIN(stage) OVER by_version <> MAX(stage) OVER by_version AS disputed
    FROM deliveries
    WHERE at <= :now
    WINDOW by_version AS (PARTITION BY deal_id, target, version)
),
checks AS (
    -- Keep missing targets visible. Reduce each event stream before joining.
    SELECT d.id, t.target, r.stage, r.version,
           CASE
               WHEN r.version IS NULL THEN 'missing'
               WHEN r.version > d.version THEN 'ahead'
               WHEN r.disputed THEN 'conflict'
               WHEN r.last_arrival < r.version THEN 'late'
               WHEN r.version < d.version THEN 'stale'
               WHEN r.stage <> t.expected THEN 'unexpected'
               ELSE 'current'
           END AS flag
    FROM deals AS d
    CROSS JOIN targets AS t
    LEFT JOIN ranked AS r
      ON r.deal_id = d.id AND r.target = t.target AND r.rn = 1
),
paired AS (
    SELECT d.*, h.stage AS marketing, h.version AS marketing_version,
           z.stage AS success, z.version AS success_version,
           h.flag AS hs, z.flag AS cz,
           strftime('%s', :now) - strftime('%s', d.updated) AS age_seconds
    FROM deals AS d
    JOIN checks AS h ON h.id = d.id AND h.target = 'HubSpot'
    JOIN checks AS z ON z.id = d.id AND z.target = 'ChurnZero'
    WHERE d.updated <= :now
),
classified AS (
    SELECT *,
           CASE
               WHEN hs IN ('ahead', 'conflict', 'unexpected', 'late')
                 OR cz IN ('ahead', 'conflict', 'unexpected', 'late') THEN 'review'
               WHEN hs = 'current' AND cz = 'current' THEN 'clear'
               WHEN age_seconds < 900 THEN 'wait'
               ELSE 'repair'
           END AS decision
    FROM paired
)
SELECT id, name, owner, region, amount, version, updated,
       marketing, marketing_version, success, success_version, decision,
       hs = 'late' AS read_marketing, cz = 'late' AS read_success,
       CASE
           WHEN hs = 'ahead' THEN 'HubSpot has a newer version than Salesforce.'
           WHEN cz = 'ahead' THEN 'ChurnZero has a newer version than Salesforce.'
           WHEN hs = 'conflict' THEN 'HubSpot shows conflicting states for the same version.'
           WHEN cz = 'conflict' THEN 'ChurnZero shows conflicting states for the same version.'
           WHEN hs = 'unexpected' THEN 'The HubSpot delivery says prospect at the sale version. Expected customer.'
           WHEN cz = 'unexpected' THEN 'The ChurnZero delivery says pending at the sale version. Expected active.'
           WHEN hs = 'late' AND cz = 'late' THEN 'Both systems received older versions last.'
           WHEN hs = 'late' THEN 'HubSpot received an older version last.'
           WHEN cz = 'late' THEN 'ChurnZero received an older version last.'
           WHEN decision = 'clear' THEN 'Both delivery histories match the closed sale.'
           WHEN decision = 'wait' THEN 'The sale is within the 15-minute sync window.'
           WHEN hs <> 'current' AND cz <> 'current' THEN 'Neither delivery history shows the current sale version.'
           WHEN hs = 'missing' THEN 'No HubSpot delivery was recorded by the cutoff.'
           WHEN cz = 'missing' THEN 'No ChurnZero delivery was recorded by the cutoff.'
           WHEN hs = 'stale' THEN 'The highest HubSpot delivery version trails the sale.'
           ELSE 'The highest ChurnZero delivery version trails the sale.'
       END AS reason
FROM classified
ORDER BY id;
