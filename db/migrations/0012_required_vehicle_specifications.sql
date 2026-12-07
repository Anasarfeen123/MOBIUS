-- Category-specific mandatory specifications; empty by default for legacy profiles.
BEGIN;
SET search_path = mobius, public;

ALTER TABLE category_profile
    ADD COLUMN required_specifications text[] NOT NULL DEFAULT '{}';

CREATE FUNCTION missing_required_vehicle_specs(version_id uuid)
RETURNS TABLE (variant_id uuid, code text)
LANGUAGE sql STABLE SET search_path = mobius, public AS $$
    SELECT v.id, required.code
    FROM mobius.vehicle_variant v
    JOIN mobius.category_profile p
      ON p.subcategory_code = v.subcategory_code
     AND p.powertrain_code = v.powertrain_code
    CROSS JOIN LATERAL unnest(p.required_specifications) AS required(code)
    LEFT JOIN mobius.vehicle_specification s
      ON s.variant_id = v.id AND s.code = required.code
    LEFT JOIN mobius.source src ON src.id = s.source_id
    LEFT JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id
      AND (s.id IS NULL OR s.quality->>'verification' IS DISTINCT FROM 'verified'
           OR s.source_id IS NULL OR nullif(s.locator, '') IS NULL
           OR l.may_store_values IS DISTINCT FROM true
           OR l.may_redistribute_values IS DISTINCT FROM true);
$$;

CREATE FUNCTION trg_required_vehicle_specs_publish()
RETURNS trigger LANGUAGE plpgsql SET search_path = mobius, public AS $$
DECLARE missing record;
BEGIN
    IF NEW.status = 'published' AND OLD.status <> 'published' THEN
        SELECT * INTO missing FROM mobius.missing_required_vehicle_specs(NEW.id) LIMIT 1;
        IF FOUND THEN
            RAISE EXCEPTION 'mandatory specification % missing or unverified for variant %',
                missing.code, missing.variant_id USING ERRCODE = 'MB002';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER required_vehicle_specs_publish
BEFORE UPDATE OF status ON dataset_version
FOR EACH ROW EXECUTE FUNCTION trg_required_vehicle_specs_publish();

COMMIT;
