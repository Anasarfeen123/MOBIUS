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

## Flow mappings

flow_mappings.toml distinguishes verified and provisional entries.
load_verified_flow_mappings() returns only verified mappings. The current
fixture establishes five flow codes and their product/elementary distinction,
but it does not settle the elementary compartment or authoritative ID for
co2_fossil_air. That mapping is unresolved. Product flow UUIDs in the
fixture are test-only placeholders, not registered or authoritative
openLCA flows. register_product_flows() is retained as a compatibility name
but now only verifies explicitly configured existing mappings. It never
creates flows or generates UUIDs.

Until the team supplies authoritative flow IDs, flow properties, units and
elementary-flow compartment semantics, the real PostgreSQL export fails
closed. The fixture's synthetic mappings are used only by isolated tests.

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

api/engine.lock.toml pins olca-ipc and olca-schema to 2.7.0 and records
openLCA Desktop 2.7 as the operator-verified target. Initialization refuses a
Python library mismatch. The current Desktop IPC protocol has no compatible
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

The fallback returns total impact, elementary inventory, process scaling,
process contributions and seven stage contributions. Stage totals must
reconcile with the total within relative tolerance 1e-6. The currently
available exchange schema does not distinguish a substitution credit from a
negative elementary inventory exchange. Consequently the fallback preserves
negative contributions but cannot yet enforce the MOBIUS rule that
substitution credits are reported separately below zero and excluded from the
base lifecycle total. That requires an explicit data contract from the owning
schema/data tracks.

The generic unit conversion helper requires an explicit same-family
declaration. Export conversion uses the MOBIUS unit factor and configured
openLCA mapping factor; PostgreSQL export also reads the unit-family code.
Mappings should declare unit_family_code so a mismatch is refused.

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
   configuration. V6 remains blocked until that independent comparison is
   actually run.

The current verified flow mapping configuration is intentionally empty. The
database-to-IPC call therefore stops with an actionable unmapped-flow error
until the team provides and verifies the flow catalogue mapping and the
dataset contains a complete provider-linked product system.

This repository currently has no verified flow mappings, no complete
seven-stage Nexon petrol or Nexon.ev product system, and no supplied complete
IPCC AR6 factor set for the fallback. Thus the engine code and mocked workflow
are testable, but no real vehicle calculation or engine equivalence claim is
available.
