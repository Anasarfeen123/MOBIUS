-- Prerequisite for migration 0034. This role receives no permissions here.
DO $$
BEGIN
    IF to_regrole('mobius_private_reader') IS NULL THEN
        CREATE ROLE mobius_private_reader
            NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END $$;
