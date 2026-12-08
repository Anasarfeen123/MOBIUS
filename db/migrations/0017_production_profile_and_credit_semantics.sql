-- Track 3: remove obsolete production battery_ef requirement, add explicit EOL credit/removal
-- semantics on exchanges, and separate internal calculation blockers from public redistribution.
BEGIN;
SET search_path = mobius, public;

UPDATE mobius.category_profile_production
SET required_parameters = array_remove(required_parameters, 'battery_ef')
WHERE subcategory_code = 'CAR_COMPACT_SUV'
  AND powertrain_code = 'BEV'
  AND 'battery_ef' = ANY(required_parameters);

ALTER TABLE mobius.exchange
    ADD COLUMN IF NOT EXISTS credit_kind text,
    ADD COLUMN IF NOT EXISTS credit_evidence text;

DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'mobius.exchange'::regclass AND conname = 'exchange_credit_kind_check'
    ) THEN
        ALTER TABLE mobius.exchange
            ADD CONSTRAINT exchange_credit_kind_check CHECK (
                credit_kind IS NULL
                OR credit_kind IN ('avoided_product', 'biogenic_removal', 'negative_elementary_flow')
            );
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'mobius.exchange'::regclass AND conname = 'exchange_credit_negative_elementary_check'
    ) THEN
        ALTER TABLE mobius.exchange
            ADD CONSTRAINT exchange_credit_negative_elementary_check CHECK (
                credit_kind IS NULL OR (is_elementary AND amount < 0)
            );
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'mobius.exchange'::regclass AND conname = 'exchange_avoided_product_evidence_check'
    ) THEN
        ALTER TABLE mobius.exchange
            ADD CONSTRAINT exchange_avoided_product_evidence_check CHECK (
                credit_kind IS DISTINCT FROM 'avoided_product'
                OR nullif(btrim(credit_evidence), '') IS NOT NULL
            );
    END IF;
END $$;

CREATE OR REPLACE FUNCTION mobius.internal_calculation_blockers(version_id uuid)
RETURNS TABLE (rule text, item text, detail text)
LANGUAGE sql STABLE SET search_path = mobius, public AS $$
    SELECT b.rule, b.item, b.detail
    FROM mobius.publish_blockers(version_id) b
    WHERE b.rule <> 'LICENCE_FORBIDS_REDISTRIBUTE'
    UNION ALL
    SELECT 'REFERENCE_ONLY_DATASET', d.label, 'research_reference_only datasets cannot run calculations'
    FROM mobius.dataset_version d
    WHERE d.id = version_id AND d.research_reference_only
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_TRANSFORM', s.citation_key, 'licence ' || l.code
    FROM mobius.process p
    JOIN mobius.exchange x ON x.process_id = p.id
    JOIN mobius.exchange_source es ON es.exchange_id = x.id
    JOIN mobius.source s ON s.id = es.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    WHERE p.dataset_version_id = version_id AND NOT l.may_transform_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_TRANSFORM', s.citation_key, 'licence ' || l.code
    FROM mobius.parameter p
    JOIN mobius.source s ON s.id = p.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    WHERE p.dataset_version_id = version_id AND NOT l.may_transform_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_TRANSFORM', src.citation_key, 'vehicle source licence ' || l.code
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_specification s ON s.variant_id = v.id
    JOIN mobius.source src ON src.id = s.source_id
    JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id AND NOT l.may_transform_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_TRANSFORM', src.citation_key, 'composition source licence ' || l.code
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_composition c ON c.variant_id = v.id
    JOIN mobius.source src ON src.id = c.source_id
    JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id AND NOT l.may_transform_values
$$;

COMMIT;
