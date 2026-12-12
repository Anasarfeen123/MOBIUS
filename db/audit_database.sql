-- Read-only operational audit. Requires migrations through 0031 and a curator connection.
-- Counts only: no numerical source values, documents, observation payloads or URLs.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path = mobius, public;

SELECT label, status, is_synthetic, research_reference_only, parent_label,
       process_count AS processes, parameter_count AS parameters, exchange_count AS exchanges,
       variant_count AS variants, specification_count AS specifications,
       composition_row_count AS composition_rows, product_system_count AS product_systems,
       run_count AS runs
FROM v_dataset_inventory ORDER BY label;

WITH scientific AS MATERIALIZED (
    SELECT id, label FROM dataset_version WHERE NOT is_synthetic AND NOT research_reference_only
)
SELECT d.label, b.rule, count(*) AS blockers
FROM scientific d CROSS JOIN LATERAL mobius.publish_blockers(d.id) b
GROUP BY d.label, b.rule ORDER BY d.label, b.rule;

SELECT d.label, (SELECT count(*) FROM mobius.boundary_violations(d.id)) AS boundary_violations
FROM dataset_version d WHERE NOT d.is_synthetic AND NOT d.research_reference_only
ORDER BY d.label;

SELECT count(*) AS sources FROM mobius_private.evidence_source;
SELECT count(*) AS observations FROM mobius_private.evidence_observation;
SELECT count(*) AS observation_aliases FROM mobius_private.evidence_observation_alias;
SELECT count(*) AS coverage_rows FROM mobius_private.evidence_coverage;
SELECT count(*) AS gap_rows FROM mobius_private.evidence_gap;
SELECT count(*) AS reference_parameter_links FROM mobius_private.reference_parameter_link;
SELECT count(*) AS private_vehicle_facts FROM mobius_private.vehicle_fact;
SELECT count(*) AS private_vehicle_text_facts FROM mobius_private.vehicle_text_fact;
SELECT count(*) AS private_maintenance_schedules FROM mobius_private.maintenance_schedule;

SELECT d.label, p.verification, count(*) AS parameters
FROM dataset_version d JOIN parameter p ON p.dataset_version_id = d.id
WHERE d.research_reference_only
GROUP BY d.label, p.verification ORDER BY d.label, p.verification;

ROLLBACK;
