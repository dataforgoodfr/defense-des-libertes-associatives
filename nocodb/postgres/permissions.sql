-- Users and permissions of the case schema "cas" (schema.sql): one PostgreSQL user per NocoDB project. NocoDB's free
-- plan cannot restrict rights per table, field or row, so PostgreSQL enforces them: whatever a NocoDB user does goes
-- through the user of their project.
--
--   | What                                         | administrateur | partenaire                       |
--   |----------------------------------------------|----------------|----------------------------------|
--   | Read every table                             | yes            | yes                              |
--   | Create / edit / delete reference lists       | yes            | no (pick values only)            |
--   | Create / edit / delete cases and their data  | yes            | yes, every case, any author      |
--   | Change a case's status                       | yes            | yes, except to "Validé"          |
--
-- installer.py runs it after schema.sql, and alone after a restore (installer.py --droits), always in a transaction:
-- every statement can be rerun. It sets the psql variables administrateur_password and partenaire_password.
-- Runs as the owner of "cas", the add-on user: its only special attribute is CREATEROLE.
-- A new table gets no right by default: NocoDB does not show a table its user cannot read.
-- Schema changes (ALTER, DROP, TRUNCATE) stay with the owner.

SET LOCAL search_path = cas;

-- Users ------------------------------------------------------------------------------------------
-- Created only if missing. CREATE ROLE's defaults: no superuser, no CREATEDB, no CREATEROLE.
SELECT format('CREATE ROLE %I', r) FROM unnest(ARRAY['administrateur', 'partenaire']) r
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = r) \gexec
ALTER ROLE administrateur LOGIN PASSWORD :'administrateur_password';
ALTER ROLE partenaire LOGIN PASSWORD :'partenaire_password';

-- Permissions ------------------------------------------------------------------------------------

GRANT USAGE ON SCHEMA cas TO administrateur, partenaire;

-- Administrateur: no restriction on the case data. Nothing outside schema "cas".
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA cas TO administrateur;

-- Partenaire, reference lists: read only. Choosing a value (a commune, a motif…) writes to the case or to a link
-- table, never to the list itself.
GRANT SELECT ON region, commune, type_entrave, motif, consequence, secteur, type_cible, type_auteur, echelon,
  organisation, orientation_politique TO partenaire;

-- Partenaire, cases and the records a case creates: authors, reporting organisations, sources, structures, and the
-- link tables that attach a case to a source, a structure or a reference value.
GRANT SELECT, INSERT, UPDATE, DELETE ON cas, cas_auteur, cas_organisation, source, structure,
  cas_structure, cas_source, cas_type_entrave, cas_motif, cas_consequence, cas_secteur, cas_type_cible TO partenaire;

-- Partenaire, status: only an administrateur sets a case to "Validé". A partenaire may still edit, un-validate or
-- delete a case that is already validated.
-- A trigger rather than row-level security: RLS skips a forbidden update silently and NocoDB reports success.
-- Plain RAISE EXCEPTION (P0001): NocoDB shows its message, whereas it replaces the one of 42501.
-- SECURITY INVOKER (the default) on purpose: current_user is the role of the NocoDB project.
CREATE OR REPLACE FUNCTION garde_validation() RETURNS trigger LANGUAGE plpgsql SET search_path = cas, pg_temp AS $$
BEGIN
  IF current_user = 'partenaire' AND NEW.statut = 'Validé'
     AND (TG_OP = 'INSERT' OR OLD.statut IS DISTINCT FROM 'Validé') THEN
    RAISE EXCEPTION 'Seul un administrateur peut valider un cas';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS b_statut ON cas;
CREATE TRIGGER b_statut BEFORE INSERT OR UPDATE ON cas FOR EACH ROW EXECUTE FUNCTION garde_validation();
