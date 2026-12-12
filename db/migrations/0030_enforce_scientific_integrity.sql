BEGIN;

-- Serialize the preflight and constraint installation with existing writers.
LOCK TABLE mobius.dataset_version, mobius.unit_family, mobius.unit, mobius.process,
    mobius.exchange, mobius.exchange_source, mobius.parameter, mobius.vehicle_variant,
    mobius.vehicle_composition, mobius.calc_run, mobius.result, mobius.result_stage,
    mobius.hybrid_result_detail, mobius_private.vehicle_fact, mobius_private.evidence_observation,
    mobius_private.nexon_estimate_scenario, mobius_private.nexon_estimate_mass,
    mobius_private.research_scenario, mobius_private.research_mass IN SHARE ROW EXCLUSIVE MODE;

DO $$
DECLARE failures jsonb;
BEGIN
    SELECT jsonb_object_agg(rule, violations) INTO failures
    FROM (SELECT rule, count(*) AS violations
          FROM mobius_private.scientific_integrity_preflight() GROUP BY rule) issues;
    IF failures IS NOT NULL THEN
        RAISE EXCEPTION 'Scientific integrity preflight failed'
            USING ERRCODE = '23514', DETAIL = failures::text,
                  HINT = 'Inspect mobius_private.scientific_integrity_preflight() as an authorized owner.';
    END IF;
END $$;

ALTER TABLE mobius.unit_family ADD CONSTRAINT unit_family_version_key UNIQUE (dataset_version_id, id);
ALTER TABLE mobius.unit ADD CONSTRAINT unit_family_same_version
    FOREIGN KEY (dataset_version_id, family_id) REFERENCES mobius.unit_family(dataset_version_id, id);
ALTER TABLE mobius.vehicle_variant ADD CONSTRAINT vehicle_variant_version_key UNIQUE (dataset_version_id, id);
ALTER TABLE mobius.calc_run ADD CONSTRAINT run_variant_same_version
    FOREIGN KEY (dataset_version_id, variant_id) REFERENCES mobius.vehicle_variant(dataset_version_id, id);

-- RESTRICT also stops replacement of a referenced ID by another version in
-- a single statement. The composite edges already include the owning version.
ALTER TABLE mobius.exchange
    DROP CONSTRAINT exchange_process_id_fkey,
    DROP CONSTRAINT exchange_unit_id_fkey,
    DROP CONSTRAINT exchange_provider_id_fkey,
    ADD CONSTRAINT exchange_process_id_fkey FOREIGN KEY (process_id)
        REFERENCES mobius.process(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    ADD CONSTRAINT exchange_unit_id_fkey FOREIGN KEY (unit_id)
        REFERENCES mobius.unit(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    ADD CONSTRAINT exchange_provider_id_fkey FOREIGN KEY (provider_id)
        REFERENCES mobius.process(id) ON UPDATE RESTRICT ON DELETE RESTRICT;
ALTER TABLE mobius.vehicle_composition
    DROP CONSTRAINT vehicle_composition_variant_id_fkey,
    DROP CONSTRAINT vehicle_composition_material_process_id_fkey,
    ADD CONSTRAINT vehicle_composition_variant_id_fkey FOREIGN KEY (variant_id)
        REFERENCES mobius.vehicle_variant(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    ADD CONSTRAINT vehicle_composition_material_process_id_fkey FOREIGN KEY (material_process_id)
        REFERENCES mobius.process(id) ON UPDATE RESTRICT ON DELETE RESTRICT;

-- Indirect joins retain their existing storage shape. Provider ownership is fixed
-- after insertion, so changing the referenced row cannot invalidate a checked edge.
CREATE FUNCTION mobius_private.trg_keep_version_owner() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.dataset_version_id IS DISTINCT FROM OLD.dataset_version_id THEN
        RAISE EXCEPTION 'Version-owned %.% records must be copied into a successor version', TG_TABLE_SCHEMA, TG_TABLE_NAME
            USING ERRCODE = '23514', CONSTRAINT = 'fixed_dataset_ownership';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER process_version_owner_fixed BEFORE UPDATE OF dataset_version_id ON mobius.process
    FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_keep_version_owner();
CREATE TRIGGER unit_version_owner_fixed BEFORE UPDATE OF dataset_version_id ON mobius.unit
    FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_keep_version_owner();
CREATE TRIGGER variant_version_owner_fixed BEFORE UPDATE OF dataset_version_id ON mobius.vehicle_variant
    FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_keep_version_owner();

CREATE FUNCTION mobius_private.trg_same_version_edge() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
DECLARE problem text;
BEGIN
    CASE TG_RELID
    WHEN 'mobius.exchange'::regclass THEN
        SELECT CASE
            WHEN u.dataset_version_id <> p.dataset_version_id THEN 'exchange_unit_same_version'
            WHEN provider.dataset_version_id <> p.dataset_version_id THEN 'exchange_provider_same_version'
        END INTO problem
        FROM mobius.process p JOIN mobius.unit u ON u.id = NEW.unit_id
        LEFT JOIN mobius.process provider ON provider.id = NEW.provider_id WHERE p.id = NEW.process_id;
    WHEN 'mobius.vehicle_composition'::regclass THEN
        SELECT 'composition_material_same_version' INTO problem
        FROM mobius.vehicle_variant v JOIN mobius.process p ON p.id = NEW.material_process_id
        WHERE v.id = NEW.variant_id AND v.dataset_version_id <> p.dataset_version_id;
    WHEN 'mobius.hybrid_result_detail'::regclass THEN
        SELECT 'hybrid_result_same_version' INTO problem
        FROM mobius.result r JOIN mobius.calc_run c ON c.id = r.run_id
        WHERE r.id = NEW.result_id AND NEW.dataset_version_id <> c.dataset_version_id;
    ELSE
        RAISE EXCEPTION 'Unexpected scientific edge trigger relation' USING ERRCODE = '42501';
    END CASE;
    IF problem IS NOT NULL THEN
        RAISE EXCEPTION 'Scientific dataset relationship violates %', problem
            USING ERRCODE = '23503', CONSTRAINT = problem;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER exchange_same_version AFTER INSERT OR UPDATE OF process_id, unit_id, provider_id ON mobius.exchange
    FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_same_version_edge();
CREATE TRIGGER composition_same_version AFTER INSERT OR UPDATE OF variant_id, material_process_id
    ON mobius.vehicle_composition FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_same_version_edge();
CREATE TRIGGER hybrid_result_same_version AFTER INSERT OR UPDATE OF result_id, dataset_version_id
    ON mobius.hybrid_result_detail FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_same_version_edge();
REVOKE ALL ON FUNCTION mobius_private.trg_keep_version_owner(),
    mobius_private.trg_same_version_edge() FROM PUBLIC;

ALTER TABLE mobius.dataset_version ADD CONSTRAINT dataset_parent_not_self CHECK (parent_id <> id);
CREATE TABLE mobius_private.dataset_lineage_lock (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton)
);
INSERT INTO mobius_private.dataset_lineage_lock DEFAULT VALUES;
REVOKE ALL ON mobius_private.dataset_lineage_lock FROM PUBLIC;

CREATE FUNCTION mobius_private.trg_dataset_lineage() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
BEGIN
    IF TG_RELID <> 'mobius.dataset_version'::regclass THEN
        RAISE EXCEPTION 'Unexpected lineage trigger relation' USING ERRCODE = '42501';
    END IF;
    IF NEW.parent_id IS NULL OR (TG_OP = 'UPDATE' AND NEW.parent_id IS NOT DISTINCT FROM OLD.parent_id) THEN
        RETURN NULL;
    END IF;
    -- A tuple write serializes concurrent graph edits. Under stronger isolation,
    -- a stale writer gets a serialization failure rather than checking a stale graph.
    UPDATE mobius_private.dataset_lineage_lock SET singleton = true WHERE singleton;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Dataset lineage lock is unavailable' USING ERRCODE = '55000';
    END IF;
    IF EXISTS (
        WITH RECURSIVE ancestry(id) AS (
            SELECT NEW.parent_id
            UNION
            SELECT d.parent_id FROM ancestry a JOIN mobius.dataset_version d ON d.id = a.id
            WHERE d.parent_id IS NOT NULL
        )
        SELECT FROM ancestry WHERE id = NEW.id
    ) THEN
        RAISE EXCEPTION 'Dataset lineage cannot contain a cycle'
            USING ERRCODE = '23514', CONSTRAINT = 'dataset_lineage_acyclic';
    END IF;
    RETURN NULL;
END $$;

-- AFTER sees every changed row in a multi-row statement.
CREATE TRIGGER dataset_lineage_acyclic AFTER INSERT OR UPDATE OF parent_id ON mobius.dataset_version
    FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_dataset_lineage();
REVOKE ALL ON FUNCTION mobius_private.trg_dataset_lineage() FROM PUBLIC;

ALTER TABLE mobius.parameter
    ADD CONSTRAINT parameter_finite CHECK (mobius.finite_number(base_value)
        AND (low_value IS NULL OR mobius.finite_number(low_value))
        AND (high_value IS NULL OR mobius.finite_number(high_value))),
    ADD CONSTRAINT parameter_unit_contract CHECK (mobius.parameter_unit_in_domain(code, unit_symbol)),
    ADD CONSTRAINT parameter_scientific_domain CHECK (mobius.parameter_value_in_domain(code, base_value)
        AND (low_value IS NULL OR mobius.parameter_value_in_domain(code, low_value))
        AND (high_value IS NULL OR mobius.parameter_value_in_domain(code, high_value))),
    ADD CONSTRAINT parameter_default_inside_range CHECK (synthetic_range_exception IS NOT NULL
        OR ((low_value IS NULL OR low_value <= base_value) AND (high_value IS NULL OR base_value <= high_value)));
ALTER TABLE mobius.unit ADD CONSTRAINT unit_factor_finite CHECK (mobius.finite_number(factor_to_reference));
ALTER TABLE mobius.exchange ADD CONSTRAINT exchange_amount_finite CHECK (mobius.finite_number(amount));
ALTER TABLE mobius.exchange_source ADD CONSTRAINT exchange_reported_value_finite CHECK (mobius.finite_number(reported_value));
ALTER TABLE mobius.vehicle_variant ADD CONSTRAINT variant_kerb_weight_finite CHECK (mobius.finite_number(kerb_weight_kg));
ALTER TABLE mobius.vehicle_composition ADD CONSTRAINT composition_mass_range CHECK (
    mobius.finite_number(mass_kg)
    AND (mass_low_kg IS NULL OR (mobius.finite_number(mass_low_kg) AND mass_low_kg BETWEEN 0 AND mass_kg))
    AND (mass_high_kg IS NULL OR (mobius.finite_number(mass_high_kg) AND mass_high_kg >= mass_kg)));
ALTER TABLE mobius.result ADD CONSTRAINT result_amounts_finite CHECK (
    mobius.finite_number(total_kg_co2e) AND mobius.finite_number(eol_credit_kg_co2e));
ALTER TABLE mobius.result_stage ADD CONSTRAINT stage_amount_finite CHECK (mobius.finite_number(kg_co2e));
ALTER TABLE mobius.hybrid_result_detail ADD CONSTRAINT hybrid_amounts_finite CHECK (
    mobius.finite_number(numpy_kg_co2e) AND mobius.finite_number(openlca_kg_co2e));
ALTER TABLE mobius_private.vehicle_fact ADD CONSTRAINT vehicle_fact_finite CHECK (mobius.finite_number(value));
ALTER TABLE mobius_private.evidence_observation ADD CONSTRAINT evidence_value_finite CHECK (mobius.finite_number(value));
ALTER TABLE mobius_private.nexon_estimate_scenario ADD CONSTRAINT estimate_target_finite CHECK (mobius.finite_number(target_mass_kg));
ALTER TABLE mobius_private.nexon_estimate_mass ADD CONSTRAINT estimate_mass_finite CHECK (mobius.finite_number(mass_kg));
ALTER TABLE mobius_private.research_scenario ADD CONSTRAINT research_kerb_finite CHECK (mobius.finite_number(kerb_mass_kg));
ALTER TABLE mobius_private.research_mass ADD CONSTRAINT research_mass_finite CHECK (mobius.finite_number(mass_kg));

COMMIT;
