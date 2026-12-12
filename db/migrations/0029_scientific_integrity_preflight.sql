BEGIN;

-- Record an explicit review decision without changing any scientific operand.
ALTER TABLE mobius.parameter ADD COLUMN synthetic_range_exception text;
COMMENT ON COLUMN mobius.parameter.synthetic_range_exception IS
    'Curator-approved reason to allow a synthetic default outside its declared sensitivity interval.';

CREATE FUNCTION mobius_private.trg_synthetic_range_exception() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
DECLARE
    actor name := coalesce(nullif(current_setting('role'), 'none'), session_user::text);
    table_owner oid;
BEGIN
    IF TG_RELID <> 'mobius.parameter'::regclass THEN
        RAISE EXCEPTION 'Unexpected exception trigger relation' USING ERRCODE = '42501';
    END IF;

    IF NEW.synthetic_range_exception IS NOT NULL AND (
        NEW.synthetic_range_exception !~ '[^[:space:]]' OR NOT EXISTS (
            SELECT FROM mobius.dataset_version d
            WHERE d.id = NEW.dataset_version_id AND d.is_synthetic AND d.status = 'draft'
        )
    ) THEN
        RAISE EXCEPTION 'A range exception needs a reason and a synthetic draft'
            USING ERRCODE = '23514', CONSTRAINT = 'parameter_synthetic_exception';
    END IF;

    IF (TG_OP = 'INSERT' AND NEW.synthetic_range_exception IS NOT NULL)
       OR (TG_OP = 'UPDATE' AND NEW.synthetic_range_exception IS DISTINCT FROM OLD.synthetic_range_exception) THEN
        SELECT c.relowner INTO table_owner FROM pg_class c WHERE c.oid = TG_RELID;
        IF NOT pg_has_role(actor, table_owner, 'USAGE')
           AND NOT coalesce(pg_has_role(actor, to_regrole('mobius_curator')::oid, 'USAGE'), false)
           AND NOT coalesce(pg_has_role(actor, to_regrole('mobius_migrator')::oid, 'USAGE'), false) THEN
            RAISE EXCEPTION 'Synthetic range exceptions require curator authority' USING ERRCODE = '42501';
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER parameter_synthetic_exception_guard
    BEFORE INSERT OR UPDATE OF synthetic_range_exception, dataset_version_id ON mobius.parameter
    FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_synthetic_range_exception();
REVOKE ALL ON FUNCTION mobius_private.trg_synthetic_range_exception() FROM PUBLIC;

-- Mirror the engine's existing physical and scenario domains. Unknown record codes
-- still require finite, ordered values, without an invented scientific domain.
CREATE FUNCTION mobius.parameter_value_in_domain(code text, value double precision)
RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT SET search_path = pg_catalog, pg_temp AS $$
    SELECT CASE
        WHEN code IN ('eta_chg', 'charging_efficiency', 'k_rw') THEN value > 0 AND value <= 1
        WHEN code IN ('lambda_td', 'td_loss_share', 'e20_fe_penalty_e20_tuned', 'e20_fe_penalty_e10_tuned')
            THEN value >= 0 AND value < 1
        WHEN code IN ('grid_coal_share', 'e20_ethanol_share', 'cast_al_recycled_share', 'uf_ev')
            THEN value BETWEEN 0 AND 1
        WHEN code IN ('eta_batt', 'fe_test', 'ncv', 'petrol_ncv', 'density', 'petrol_density',
                      'ethanol_lhv_mj_per_l', 'ethanol_density_kg_per_l', 'lifetime_km')
            THEN value > 0
        WHEN code IN ('grid_ef', 'battery_ef', 'battery_kwh', 'ef_fuel', 'petrol_co2_ef',
                      'gasoline_wtt_g_co2e_per_mj', 'ethanol_wtt_g_co2e_per_mj',
                      'ethanol_iluc_kg_co2e_per_l', 'coal_mining_ch4_per_mwh',
                      'coal_transport_per_mwh', 'grid_ch4_per_kwh', 'grid_n2o_per_kwh',
                      'h2_wtt_kg_co2e_per_kg')
            THEN value >= 0
        ELSE true
    END
$$;

-- Unit contracts from parameter_resolution.py, including its source-unit conversions.
-- fe_test can carry either dimension in storage. The API selects the powertrain-specific unit.
CREATE FUNCTION mobius.parameter_unit_in_domain(code text, unit_symbol text)
RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT SET search_path = pg_catalog, pg_temp AS $$
    SELECT unit_symbol ~ '[^[:space:]]' AND CASE
        WHEN code IN ('eta_chg', 'charging_efficiency', 'lambda_td', 'td_loss_share', 'uf_ev')
            THEN unit_symbol = 'fraction'
        WHEN code IN ('density', 'petrol_density') THEN unit_symbol IN ('kg/L', 'kg/m3')
        WHEN code IN ('ncv', 'petrol_ncv') THEN unit_symbol = 'MJ/kg'
        WHEN code IN ('ef_fuel', 'petrol_co2_ef') THEN unit_symbol IN ('kg CO2/GJ', 'kg CO2/TJ')
        WHEN code = 'grid_ef' THEN unit_symbol IN ('kg CO2/kWh', 'tCO2/MWh')
        WHEN code = 'lifetime_km' THEN unit_symbol = 'km'
        WHEN code = 'fe_test' THEN lower(regexp_replace(unit_symbol, '\s', '', 'g')) IN ('km/l', 'km/kg')
        WHEN code = 'h2_wtt_kg_co2e_per_kg'
            THEN replace(lower(regexp_replace(translate(unit_symbol, '₂ₑ', '2e'), '\s', '', 'g')),
                         'co2eq', 'co2e') = 'kgco2e/kgh2'
        ELSE true
    END
$$;

-- Float and numeric both support infinities and NaN in PostgreSQL 16. NULL stays optional.
CREATE FUNCTION mobius.finite_number(value double precision)
RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT SET search_path = pg_catalog, pg_temp AS $$
    SELECT value > '-Infinity'::double precision AND value < 'Infinity'::double precision
$$;

CREATE FUNCTION mobius.finite_number(value numeric)
RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT SET search_path = pg_catalog, pg_temp AS $$
    SELECT value > '-Infinity'::numeric AND value < 'Infinity'::numeric
$$;

CREATE FUNCTION mobius_private.scientific_integrity_preflight()
RETURNS TABLE (rule text, relation_name text, row_id text, dataset_version_id uuid)
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
    WITH RECURSIVE ancestry(id, ancestor) AS (
        SELECT d.id, d.parent_id FROM mobius.dataset_version d WHERE d.parent_id IS NOT NULL
        UNION
        SELECT a.id, d.parent_id FROM ancestry a JOIN mobius.dataset_version d ON d.id = a.ancestor
        WHERE d.parent_id IS NOT NULL
    )
    SELECT 'LINEAGE_CYCLE', 'dataset_version', id::text, id FROM ancestry WHERE id = ancestor
    UNION ALL
    SELECT 'CROSS_VERSION_UNIT_FAMILY', 'unit', u.id::text, u.dataset_version_id
    FROM mobius.unit u JOIN mobius.unit_family f ON f.id = u.family_id
    WHERE u.dataset_version_id <> f.dataset_version_id
    UNION ALL
    SELECT edge.rule, 'exchange', x.id::text, p.dataset_version_id
    FROM mobius.exchange x JOIN mobius.process p ON p.id = x.process_id
    JOIN mobius.unit u ON u.id = x.unit_id
    LEFT JOIN mobius.process provider ON provider.id = x.provider_id
    CROSS JOIN LATERAL (VALUES
        ('CROSS_VERSION_EXCHANGE_UNIT', p.dataset_version_id <> u.dataset_version_id),
        ('CROSS_VERSION_EXCHANGE_PROVIDER', p.dataset_version_id <> provider.dataset_version_id),
        ('NONFINITE_EXCHANGE', NOT mobius.finite_number(x.amount))
    ) edge(rule, invalid) WHERE edge.invalid
    UNION ALL
    SELECT problem.rule, 'vehicle_composition', c.id::text, v.dataset_version_id
    FROM mobius.vehicle_composition c JOIN mobius.vehicle_variant v ON v.id = c.variant_id
    JOIN mobius.process p ON p.id = c.material_process_id
    CROSS JOIN LATERAL (VALUES
        ('CROSS_VERSION_COMPOSITION', v.dataset_version_id <> p.dataset_version_id),
        ('INVALID_COMPOSITION_RANGE', NOT mobius.finite_number(c.mass_kg)
            OR NOT mobius.finite_number(c.mass_low_kg) OR NOT mobius.finite_number(c.mass_high_kg)
            OR c.mass_low_kg < 0 OR c.mass_low_kg > c.mass_kg OR c.mass_high_kg < c.mass_kg)
    ) problem(rule, invalid) WHERE problem.invalid
    UNION ALL
    SELECT 'CROSS_VERSION_RUN_VARIANT', 'calc_run', r.id::text, r.dataset_version_id
    FROM mobius.calc_run r JOIN mobius.vehicle_variant v ON v.id = r.variant_id
    WHERE r.dataset_version_id <> v.dataset_version_id
    UNION ALL
    SELECT 'CROSS_VERSION_HYBRID_RESULT', 'hybrid_result_detail', h.id::text, h.dataset_version_id
    FROM mobius.hybrid_result_detail h JOIN mobius.result r ON r.id = h.result_id
    JOIN mobius.calc_run c ON c.id = r.run_id WHERE h.dataset_version_id <> c.dataset_version_id
    UNION ALL
    SELECT issue.rule, 'parameter', p.id::text, p.dataset_version_id
    FROM mobius.parameter p
    CROSS JOIN LATERAL (VALUES
        ('NONFINITE_PARAMETER', NOT mobius.finite_number(p.base_value) OR NOT mobius.finite_number(p.low_value)
            OR NOT mobius.finite_number(p.high_value)),
        ('PARAMETER_UNIT', NOT mobius.parameter_unit_in_domain(p.code, p.unit_symbol)),
        ('PARAMETER_DOMAIN', NOT mobius.parameter_value_in_domain(p.code, p.base_value)
            OR NOT mobius.parameter_value_in_domain(p.code, p.low_value)
            OR NOT mobius.parameter_value_in_domain(p.code, p.high_value)),
        ('PARAMETER_DEFAULT_OUTSIDE_RANGE', p.synthetic_range_exception IS NULL
            AND (p.low_value > p.base_value OR p.high_value < p.base_value))
    ) issue(rule, invalid) WHERE issue.invalid
    UNION ALL
    SELECT 'NONFINITE_UNIT_FACTOR', 'unit', id::text, dataset_version_id FROM mobius.unit
    WHERE NOT mobius.finite_number(factor_to_reference)
    UNION ALL
    SELECT 'NONFINITE_REPORTED_VALUE', 'exchange_source', es.exchange_id::text, p.dataset_version_id
    FROM mobius.exchange_source es JOIN mobius.exchange x ON x.id = es.exchange_id
    JOIN mobius.process p ON p.id = x.process_id WHERE NOT mobius.finite_number(es.reported_value)
    UNION ALL
    SELECT 'NONFINITE_KERB_WEIGHT', 'vehicle_variant', id::text, dataset_version_id FROM mobius.vehicle_variant
    WHERE NOT mobius.finite_number(kerb_weight_kg)
    UNION ALL
    SELECT 'NONFINITE_RESULT', 'result', r.id::text, c.dataset_version_id
    FROM mobius.result r JOIN mobius.calc_run c ON c.id = r.run_id
    WHERE NOT mobius.finite_number(r.total_kg_co2e) OR NOT mobius.finite_number(r.eol_credit_kg_co2e)
    UNION ALL
    SELECT 'NONFINITE_STAGE', 'result_stage', s.result_id::text || '/' || s.stage::text, c.dataset_version_id
    FROM mobius.result_stage s JOIN mobius.result r ON r.id = s.result_id JOIN mobius.calc_run c ON c.id = r.run_id
    WHERE NOT mobius.finite_number(s.kg_co2e)
    UNION ALL
    SELECT 'NONFINITE_HYBRID_RESULT', 'hybrid_result_detail', id::text, dataset_version_id
    FROM mobius.hybrid_result_detail
    WHERE NOT mobius.finite_number(numpy_kg_co2e) OR NOT mobius.finite_number(openlca_kg_co2e)
    UNION ALL
    SELECT 'NONFINITE_PRIVATE_FACT', 'vehicle_fact', f.variant_id::text, v.dataset_version_id
    FROM mobius_private.vehicle_fact f JOIN mobius.vehicle_variant v ON v.id = f.variant_id
    WHERE NOT mobius.finite_number(f.value)
    UNION ALL
    SELECT 'NONFINITE_PRIVATE_OBSERVATION', 'evidence_observation', id::text, NULL::uuid
    FROM mobius_private.evidence_observation WHERE NOT mobius.finite_number(value)
    UNION ALL
    SELECT 'NONFINITE_PRIVATE_TARGET_MASS', 'nexon_estimate_scenario', bundle_id || '/' || scenario_id, NULL::uuid
    FROM mobius_private.nexon_estimate_scenario WHERE NOT mobius.finite_number(target_mass_kg)
    UNION ALL
    SELECT 'NONFINITE_PRIVATE_MASS', 'nexon_estimate_mass', bundle_id || '/' || scenario_id, NULL::uuid
    FROM mobius_private.nexon_estimate_mass WHERE NOT mobius.finite_number(mass_kg)
    UNION ALL
    SELECT 'NONFINITE_RESEARCH_KERB_MASS', 'research_scenario', bundle_id || '/' || scenario_id, NULL::uuid
    FROM mobius_private.research_scenario WHERE NOT mobius.finite_number(kerb_mass_kg)
    UNION ALL
    SELECT 'NONFINITE_RESEARCH_MASS', 'research_mass', bundle_id || '/' || scenario_id, NULL::uuid
    FROM mobius_private.research_mass WHERE NOT mobius.finite_number(mass_kg)
$$;
REVOKE ALL ON FUNCTION mobius_private.scientific_integrity_preflight() FROM PUBLIC;

COMMIT;
