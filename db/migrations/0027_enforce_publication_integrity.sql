BEGIN;

-- Close the preflight/installation window. Apply as the MOBIUS object owner.
LOCK TABLE mobius.dataset_version, mobius.unit_family, mobius.unit, mobius.process,
    mobius.exchange, mobius.exchange_source, mobius.parameter, mobius.vehicle_variant,
    mobius.vehicle_composition, mobius.vehicle_specification, mobius.vehicle_product_system,
    mobius.licence, mobius.source, mobius.category_profile, mobius.category_profile_production
    IN SHARE ROW EXCLUSIVE MODE;
DO $$
DECLARE
    failures jsonb;
    prior_row_security text := current_setting('row_security');
BEGIN
    PERFORM set_config('row_security', 'off', true);
    IF to_regclass('mobius_private.quarantined_dataset') IS NOT NULL THEN
        LOCK TABLE mobius_private.quarantined_dataset IN SHARE MODE;
    END IF;
    IF to_regclass('mobius_private.public_runtime_dataset_allowlist') IS NOT NULL THEN
        LOCK TABLE mobius_private.public_runtime_dataset_allowlist IN SHARE MODE;
    END IF;

    SELECT jsonb_object_agg(rule, versions) INTO failures
    FROM (SELECT rule, count(*) AS versions FROM mobius_private.publication_preflight() GROUP BY rule) f;
    IF failures IS NOT NULL THEN
        RAISE EXCEPTION 'Publication integrity preflight failed'
            USING ERRCODE = 'MB002', DETAIL = failures::text,
                  HINT = 'Inspect mobius_private.publication_preflight() as the schema owner.';
    END IF;
    PERFORM set_config('row_security', prior_row_security, true);
END $$;

ALTER TABLE mobius.dataset_version ADD CONSTRAINT draft_has_no_publisher
    CHECK (status <> 'draft' OR published_by IS NULL);

CREATE OR REPLACE FUNCTION mobius.trg_dataset_version_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
DECLARE
    actor name := coalesce(nullif(current_setting('role'), 'none'), session_user::text);
    can_import boolean;
    failures jsonb;
BEGIN
    IF TG_RELID <> 'mobius.dataset_version'::regclass THEN
        RAISE EXCEPTION 'Publication guard can only run on mobius.dataset_version'
            USING ERRCODE = '42501';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION 'Dataset versions must be inserted as draft' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'DELETE' THEN
        IF OLD.status <> 'draft' THEN
            PERFORM mobius.reject_change(TG_TABLE_NAME, TG_OP, OLD.id::text,
                'published and retired versions cannot be deleted');
        END IF;
        RETURN OLD;
    END IF;

    IF OLD.status <> 'draft' AND NOT (
        OLD.status = 'published' AND NEW.status = 'retired'
        AND (to_jsonb(NEW) - 'status') = (to_jsonb(OLD) - 'status')
    ) THEN
        PERFORM mobius.reject_change(TG_TABLE_NAME, TG_OP, OLD.id::text,
            'published and retired versions are immutable');
    END IF;

    IF NEW.id IS DISTINCT FROM OLD.id OR NEW.is_synthetic IS DISTINCT FROM OLD.is_synthetic THEN
        RAISE EXCEPTION 'Dataset identity and synthetic classification cannot change'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;

    SELECT pg_has_role(actor, c.relowner, 'USAGE')
           OR coalesce(pg_has_role(actor, to_regrole('mobius_migrator')::oid, 'USAGE'), false)
    INTO can_import FROM pg_class c WHERE c.oid = TG_RELID;

    IF NOT can_import
       AND NOT coalesce(pg_has_role(actor, to_regrole('mobius_curator')::oid, 'USAGE'), false) THEN
        RAISE EXCEPTION 'Publication or retirement requires curator authority'
            USING ERRCODE = '42501';
    END IF;

    IF OLD.status = 'draft' THEN
        IF NEW.status <> 'published' THEN
            RAISE EXCEPTION 'A draft can only transition to published' USING ERRCODE = '23514';
        END IF;
        IF (to_jsonb(NEW) - ARRAY['status','published_at','published_by'])
           IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status','published_at','published_by']) THEN
            RAISE EXCEPTION 'Commit draft metadata changes before publishing'
                USING ERRCODE = '23514';
        END IF;
        IF NOT can_import AND (
            NEW.published_at IS NOT NULL OR
            (NEW.published_by IS NOT NULL AND NEW.published_by <> actor::text)
        ) THEN
            RAISE EXCEPTION 'A curator cannot publish on behalf of another principal or backdate a publication'
                USING ERRCODE = '42501';
        END IF;

        -- Each blocker query must see curation committed while waiting for locks.
        IF current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
            RAISE EXCEPTION 'Publication requires READ COMMITTED isolation' USING ERRCODE = '25000';
        END IF;

        -- Serialize publication against inventory/provenance writers, including new rows.
        -- The mode also serializes publishers that later stamp process and parameter rows.
        LOCK TABLE mobius.unit_family, mobius.unit, mobius.process, mobius.exchange,
            mobius.exchange_source, mobius.parameter, mobius.vehicle_variant,
            mobius.vehicle_composition, mobius.vehicle_specification, mobius.vehicle_product_system,
            mobius.licence, mobius.source, mobius.category_profile, mobius.category_profile_production
            IN SHARE ROW EXCLUSIVE MODE;
        IF to_regclass('mobius_private.quarantined_dataset') IS NOT NULL THEN
            LOCK TABLE mobius_private.quarantined_dataset IN SHARE MODE;
        END IF;
        IF to_regclass('mobius_private.public_runtime_dataset_allowlist') IS NOT NULL THEN
            LOCK TABLE mobius_private.public_runtime_dataset_allowlist IN SHARE MODE;
        END IF;

        -- Check scope first so protected versions never produce scientific blocker details.
        SELECT jsonb_agg(to_jsonb(b) ORDER BY b.rule, b.item) INTO failures
        FROM mobius_private.publication_scope_blockers(OLD.id) b;
        IF failures IS NULL THEN
            SELECT jsonb_agg(to_jsonb(b) ORDER BY b.rule, b.item) INTO failures
            FROM (
                SELECT * FROM mobius_private.publication_eligibility_blockers(OLD.id)
                UNION ALL SELECT * FROM mobius_private.publication_relationship_blockers(OLD.id)
            ) b;
        END IF;
        IF failures IS NOT NULL THEN
            RAISE EXCEPTION 'PUBLISH_BLOCKED: %', (
                SELECT string_agg(b->>'rule' || ' ' || (b->>'detail'), '; ')
                FROM jsonb_array_elements(failures) b
            ) USING ERRCODE = 'MB002',
                    DETAIL = jsonb_build_object('version_id', OLD.id, 'blockers', failures)::text;
        END IF;

        NEW.published_at := coalesce(NEW.published_at, statement_timestamp());
        NEW.published_by := coalesce(nullif(btrim(NEW.published_by), ''), actor::text);
        UPDATE mobius.process SET publication_status = 'published' WHERE dataset_version_id = OLD.id;
        UPDATE mobius.parameter SET publication_status = 'published' WHERE dataset_version_id = OLD.id;
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER dataset_version_guard ON mobius.dataset_version;
CREATE TRIGGER dataset_version_guard BEFORE INSERT OR UPDATE OR DELETE ON mobius.dataset_version
    FOR EACH ROW EXECUTE FUNCTION mobius.trg_dataset_version_guard();
-- The canonical guard now evaluates these rules under the same locks and snapshot.
DROP TRIGGER required_vehicle_specs_publish ON mobius.dataset_version;

CREATE FUNCTION mobius_private.trg_publication_child_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
DECLARE
    old_row jsonb := to_jsonb(OLD);
    new_row jsonb := to_jsonb(NEW);
    old_parent uuid := (old_row->>TG_ARGV[0])::uuid;
    new_parent uuid := (new_row->>TG_ARGV[0])::uuid;
    parent_id uuid;
    version_ids uuid[] := '{}';
    version_id uuid;
BEGIN
    -- Share-lock the intermediate owner and version. This detects a stale parent
    -- under REPEATABLE READ after publication, even when an FK itself did not change.
    FOR parent_id IN SELECT DISTINCT id FROM unnest(ARRAY[old_parent, new_parent]) ids(id)
                     WHERE id IS NOT NULL ORDER BY id
    LOOP
        CASE TG_ARGV[0]
        WHEN 'dataset_version_id' THEN
            version_id := parent_id;
        WHEN 'process_id' THEN
            SELECT p.dataset_version_id INTO version_id FROM mobius.process p
            WHERE p.id = parent_id FOR SHARE;
        WHEN 'exchange_id' THEN
            SELECT p.dataset_version_id INTO version_id
            FROM mobius.exchange x JOIN mobius.process p ON p.id = x.process_id
            WHERE x.id = parent_id FOR SHARE OF x, p;
        WHEN 'variant_id' THEN
            SELECT v.dataset_version_id INTO version_id FROM mobius.vehicle_variant v
            WHERE v.id = parent_id FOR SHARE;
        END CASE;
        version_ids := array_append(version_ids, version_id);
    END LOOP;

    FOR version_id IN
        WITH locked AS MATERIALIZED (
            SELECT d.id, d.status FROM mobius.dataset_version d WHERE d.id = ANY(version_ids)
            ORDER BY d.id FOR SHARE
        )
        SELECT id FROM locked WHERE status <> 'draft'
    LOOP
        PERFORM mobius.reject_change(TG_TABLE_NAME, TG_OP, version_id::text,
            'original or destination owner is published or retired');
    END LOOP;

    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;

DO $$
DECLARE
    target record;
BEGIN
    FOR target IN SELECT * FROM (VALUES
        ('unit_family', 'dataset_version_id', 'unit_family_version_guard'),
        ('unit', 'dataset_version_id', 'unit_version_guard'),
        ('process', 'dataset_version_id', 'process_version_guard'),
        ('parameter', 'dataset_version_id', 'parameter_version_guard'),
        ('vehicle_variant', 'dataset_version_id', 'vehicle_variant_version_guard'),
        ('exchange', 'process_id', 'exchange_version_guard'),
        ('exchange_source', 'exchange_id', 'exchange_source_version_guard'),
        ('vehicle_composition', 'variant_id', 'vehicle_composition_version_guard'),
        ('vehicle_specification', 'variant_id', 'vehicle_specification_publication_guard'),
        ('vehicle_product_system', 'variant_id', 'vehicle_product_system_publication_guard')
    ) AS targets(relation_name, parent_column, trigger_name)
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON mobius.%I', target.trigger_name, target.relation_name);
        EXECUTE format('CREATE TRIGGER %I BEFORE INSERT OR UPDATE OR DELETE ON mobius.%I
            FOR EACH ROW EXECUTE FUNCTION mobius_private.trg_publication_child_guard(%L)',
            target.trigger_name, target.relation_name, target.parent_column);
    END LOOP;
END $$;

-- Invoker rights distinguish the trusted publication trigger's nested UPDATE
-- from a nested UPDATE issued by an ordinary role through its own trigger.
CREATE FUNCTION mobius_private.trg_publication_stamp_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.publication_status = 'published' AND NOT (
        TG_OP = 'UPDATE' AND pg_trigger_depth() = 2
        AND (to_jsonb(NEW) - 'publication_status') = (to_jsonb(OLD) - 'publication_status')
        AND current_user = (
            SELECT pg_get_userbyid(proowner) FROM pg_proc
            WHERE oid = 'mobius.trg_dataset_version_guard()'::regprocedure
        )
    ) THEN
        PERFORM mobius.reject_change(TG_TABLE_NAME, TG_OP, NEW.id::text,
            'published row status is assigned only by dataset publication');
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER parameter_publication_stamp_guard
    BEFORE INSERT OR UPDATE ON mobius.parameter FOR EACH ROW
    EXECUTE FUNCTION mobius_private.trg_publication_stamp_guard();
CREATE TRIGGER process_publication_stamp_guard
    BEFORE INSERT OR UPDATE ON mobius.process FOR EACH ROW
    EXECUTE FUNCTION mobius_private.trg_publication_stamp_guard();

REVOKE ALL ON FUNCTION mobius_private.trg_publication_child_guard(),
    mobius_private.trg_publication_stamp_guard(), mobius.trg_dataset_version_guard() FROM PUBLIC;

DO $$
DECLARE
    role_name text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY['mobius_app', 'mobius_curator', 'mobius_auditor',
                                    'mobius_exporter', 'mobius_team_researcher'] LOOP
        IF to_regrole(role_name) IS NOT NULL THEN
            EXECUTE format('REVOKE EXECUTE ON FUNCTION mobius.trg_dataset_version_guard() FROM %I', role_name);
        END IF;
    END LOOP;
END $$;

COMMIT;
