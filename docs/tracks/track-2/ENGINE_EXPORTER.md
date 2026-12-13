# Track 2 engine and exporter

## Data flow

PostgreSQL remains authoritative. The function build_export_from_database()
performs only SELECT queries for a draft dataset version and passes the records
to build_export(). The exporter creates olca-schema Process and Exchange
objects without writing back to PostgreSQL. Process and exchange IDs are the
stable MOBIUS IDs already stored in PostgreSQL.

Each process has exactly one quantitative reference output. Product inputs
must name the process that supplies that exact product flow, or be explicitly
marked as a cut-off with a reason. Elementary flows cannot have providers.
Unknown references, non-finite amounts, invalid directions, duplicate IDs,
provider-flow mismatches and unsupported coproducts are errors. Cut-offs stay
outside the modeled provider closure.

The openLCA importer first reads a process by its stable ID. Identical content
is accepted without another write; different content under that ID is rejected
instead of overwritten. Imported processes are read back and verified. IPC
does not offer a multi-process transaction, so a transport error during an
import can leave a partial import in the openLCA database; retrying the same
stable IDs is safe after inspecting the report.

## Flow mappings and unit conversion

`flow_mappings.toml` records the operator-attested `FLCAC_COMMONS_MERGED - Copy`
identity and read-back-verified mappings. All configured mappings remain
research scope; the default loader excludes them. Its
`[openlca_database]` section is the local record of the exact database name
that an operator checked in openLCA Desktop, who checked it, the date, and the
`manual_desktop` verification method. IPC does not expose the active database
identity. A caller loading verified mappings must also pass the name it
manually confirmed as `active_database_name`; the registry compares the two.
This is an operator attestation, not a runtime identity query. Do not fill the
record with a guessed database name or identifier.

Production mappings must include an evidence reference, exact flow UUID/name,
flow type, category, property and unit, MOBIUS unit family/reference unit,
openLCA property reference unit, and explicit conversion factors. Elementary
flows additionally require compartment and subcompartment that exactly match
the category path. `mapping_scope = "test_only"` fixtures are never returned
by the production registry and the exporter rejects them unless a test-only
opt-in is explicitly passed. The mapping registry performs read-only
descriptor checks; it never creates flows or generates UUIDs.

The 35 Nexon structural-flow mappings were activated in this registry on
12 Dec 2026 after the Track 2 operator approved the Desktop identity
attestation. Explicit research callers can request them with
`allow_research_mappings=True`; production callers cannot. IPC verification
confirmed all 292 configured mapping descriptors in the copied database.
The hosted Nexon export remains blocked by aggregate `ghg_co2e_air`,
`co2_biogenic_air`, and explicit cutoff records without providers; no complete
product system or calculation is claimed.

The exporter uses this dimensional formula:

```text
exported amount = exchange amount
                × MOBIUS unit factor to MOBIUS family reference
                × openLCA reference units per MOBIUS reference unit
                ÷ openLCA unit factor to its property reference
```

Mapping fields are named `mobius_reference_unit`,
`openlca_reference_unit`,
`mobius_reference_to_openlca_reference_factor`, and
`openlca_unit_factor`; the old ambiguous `conversion_factor` field is no
longer accepted. For the documented energy bases, 2 kWh with MOBIUS reference
kWh maps to 7.2 MJ with openLCA reference MJ using a bridge of 3.6 and target
unit factor 1. Conversely 2 MJ maps to 0.555… kWh when the target kWh unit
factor is 3.6. Same-reference kg/kg and t*km/t*km conversions use factors of
1. Incompatible unit families, mismatched MOBIUS reference units, absent
bridge definitions, non-finite factors, and non-positive factors are refused.

The fixture-specific energy candidates are not approved mappings. The openLCA
energy reference is MJ while the fixture’s MOBIUS energy-family reference is kWh; the
mapping must explicitly declare that bridge. `co2_fossil_air` remains
unresolved because the fixture/source contract does not establish an
elementary-flow subcompartment. No generic air compartment may be chosen by
name similarity.

The user-provided Desktop screenshots attest to database `MOBIUS_LCA` and
Desktop version `2.7.1`. The separate Python library pins remain
`olca-ipc==2.7.0` and `olca-schema==2.7.0`; neither library version is used as
a Desktop version. The attested catalog contains fossil CO2 flow
`349b29d1-3e58-4c66-98b9-9d1a076efd2e` and non-fossil CO2 flow
`eba59fd6-f37e-41dc-9ca3-c7ea22d602c7`, both in
`Elementary flows/Emission to air/unspecified`, with Mass/kg reference units.
Their characterization-factor tabs are empty. The fixture
`api/tests/fixtures/openlca_catalog_evidence.json` records these descriptors
for diagnostics only; it does not approve either mapping. Fossil CO2 stays
pending until the cited CEA source definition is verified as fossil CO2. The
non-fossil flow remains a separate unmapped catalog flow.

## JSON-LD and provenance

The exporter uses the pinned olca-schema serializer for openLCA Process
JSON-LD, removes serializer-generated lastChange timestamps, sorts process
and exchange output, and emits canonical JSON for stable repeated exports.
MOBIUS dataset label, stage, boundary and available process-quality metadata
are kept in openLCA otherProperties. The manifest sidecar preserves dataset
version, stable process/exchange/flow IDs, provider/cut-off semantics, unit
conversion details, boundary tags, exchange source locators, licence
permissions and attribution. Its SHA-256 is a deterministic export-manifest
content hash and includes a separate hash of the canonical openLCA process
JSON-LD. It is not by itself a calculation run snapshot or proof of
reproducibility.

serialize_process() and deserialize_process() use olca-schema, require
stable process ID/name and validate exchange flow, amount and direction.

## Product-system construction

build_product_system_plan() walks only explicit provider references starting
from the requested reference product. It rejects missing or ambiguous
providers, cycles, providers outside the export, flow-owner mismatches,
unexplained product outputs and cut-offs without reasons. The plan records the
provider closure, stage coverage, and boundary cut-offs. Production openLCA
calculation requires all seven MOBIUS stages; incomplete systems are refused.
The builder does not synthesize vehicle, component or process data.

calculate_bundle() imports the export, creates a product system using
openLCA's ONLY_DEFAULTS provider-linking mode, selects an explicit impact
method, waits for the calculation, extracts impact results, disposes the
calculation result and deletes the generated product-system object. Imported
processes remain in the openLCA database. No NumPy fallback occurs after an
IPC error.

## Engine versions, timeout and errors

api/engine.lock.toml records openLCA Desktop 2.7.1 separately from the
olca-ipc and olca-schema pins, each at 2.7.0. Initialization refuses a Python
library mismatch. The current Desktop IPC protocol has no compatible
server-version query in this integration. Set MOBIUS_OPENLCA_SERVER_VERSION
only after checking the running Desktop version; client creation refuses to
proceed when the attestation is missing or differs from the lock. The version
is recorded as operator-attested rather than runtime queried.

The HTTP session applies a request timeout; calculation polling also has a
120-second default total deadline. At most one connection retry is allowed;
read/status errors are not retried. Result handles are disposed on timeout or
calculation error, and successful results are disposed by calculate_bundle().
Callers that create a client own its HTTP session and must close it with
OpenLcaEngine.close(client).

Engine selection is explicit through MOBIUS_ENGINE=openlca (default) or
MOBIUS_ENGINE=numpy. The selected engine identity is returned by each engine
path and the existing run store pins engine kind/version. There is no
mid-calculation switching.

## NumPy matrix fallback

build_matrix_model() consumes the same validated export bundle and explicit
provider closure. Product flows are rows and processes are columns:

    A[product, process] = reference output - technosphere inputs
    A s = f
    B[elementary flow, process] = elementary outputs - elementary inputs
    g = B s
    h = c g

f is demand for one explicit reference flow. Product cut-offs are retained
as boundary metadata and excluded from the modeled technology matrix. Matrix
construction rejects coproduct allocation because no allocation contract is
present. The solver checks shapes, finiteness, matrix condition and
singularity. Negative values are preserved. Characterisation factors must be
provided explicitly for every elementary flow, with matching exchange units
and one named/versioned impact method; no default IPCC AR6 factors or implicit
unit conversions are supplied.

`build_inventory_model()` constructs the provider-closed technosphere and
biosphere matrices without characterization factors.
`NumpyEngine.calculate_inventory()` solves `A s = f`, returns `g = B s`,
process scaling and per-flow process/stage inventory contributions, and records
the NumPy engine, solver settings, functional unit, model hash, and snapshot
hash. Negative exchanges are retained. Stages with no process contribution
remain zero; processes without a stage are reported as unattributed.

`characterize_inventory()` is a separate LCIA step. It requires an explicit
requested method/version and matching caller-verified available-method
descriptor, plus an exact, complete factor set: every inventory flow must
have one factor with the matching flow ID and unit, and all factors must use
that named/versioned method and produce kg CO2e. Extra or missing factors,
unavailable methods, and incompatible units are errors. The legacy
`build_matrix_model()` and `NumpyEngine.calculate()` combined path remains for
existing callers; new inventory-only work should use the separated APIs.

The LCIA result contains total impact, per-flow impact, process contributions,
stage contributions, the selected method, and a hash that incorporates the
inventory snapshot and factor values. Stage totals must reconcile with the
total within relative tolerance 1e-6. The currently
available exchange schema does not distinguish a substitution credit from a
negative elementary inventory exchange. Consequently the fallback preserves
negative contributions but cannot yet enforce the MOBIUS rule that
substitution credits are reported separately below zero and excluded from the
base lifecycle total. That requires an explicit data contract from the owning
schema/data tracks.

The generic unit conversion helper requires an explicit same-dimension
declaration and cross-reference bridge when reference units differ. PostgreSQL
export reads the MOBIUS unit-family reference and refuses a mapping that names
a different source reference unit.

## Run tests

From api/ in the repository's prepared virtual environment:

    .\.venv\Scripts\python.exe -m pytest --basetemp=.venv\pytest-tmp
    .\.venv\Scripts\ruff.exe check app tests
    .\.venv\Scripts\ruff.exe format --check app tests
    .\.venv\Scripts\mypy.exe --strict app

PostgreSQL integration tests are opt-in and require a disposable test database
through the project's documented test configuration. They were not enabled
for this implementation run. Unit and mocked IPC tests do not establish live
PostgreSQL or Desktop/IPC parity.

## Real openLCA calculation

1. Start openLCA Desktop with IPC enabled at http://localhost:8080 and verify
   its version is 2.7, with the intended database selected.
2. Obtain team-approved mappings for every used product flow and elementary
   flow, including compartment, flow property, unit and conversion factors.
   Do not promote the provisional co2_fossil_air mapping without evidence.
3. Select a dataset version with complete, provider-linked records for all
   seven stages, an explicit functional unit and an available pinned GWP100
   impact method.
4. Install the optional locked engine dependencies with uv sync --extra
   engine, then run focused exporter/IPC tests.
5. After configuring the existing application database connection and
   verifying the Desktop version, create the configured engine with
   get_engine(get_settings()). Use
   export_and_calculate_from_database() with a read-only PostgreSQL connection,
   draft dataset label, explicit demand, and method ID. This bridge builds the
   export from PostgreSQL, then run_with_engine() creates and closes the IPC
   client. For a bundle already built by a caller, use run_with_engine()
   directly.
6. Compare only an equivalent Desktop model, boundary, unit, method and
   configuration. The standalone V6 reference fixture has passed Desktop/IPC
   parity using its pinned receipt and method hashes (see
   `V6-live-validation-2026-12-10.md`). This does not establish parity for a
   complete Nexon vehicle model or production readiness; those remain blocked
   by unverified mappings, incomplete provider-linked inventories, and method
   approval.

The configured Nexon mappings remain research-scoped; the read-only audit found
257 matching flow UUID/property/unit descriptors, but none are approved for
production use. A production database-to-IPC call must stop until the team
approves the flow mappings and the dataset contains a complete provider-linked
product system.

No flow mapping is approved for production, and there is no complete
seven-stage Nexon petrol or Nexon.ev product system or supplied complete IPCC
AR6 factor set for the fallback. Thus the engine code and mocked workflow are
testable, but no production vehicle calculation or engine equivalence claim is
available.
