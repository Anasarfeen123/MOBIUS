from getpass import getpass
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL

url = URL.create(
    "postgresql+psycopg",
    username="mobius",
    password=getpass("Recovery DB password: "),
    host="localhost",
    port=5432,
    database="mobius_recovery_20261208",
)
engine = create_engine(url)
inspector = inspect(engine)
tables = set(inspector.get_table_names())

print("\nUNIT TABLE CANDIDATES")
for table in sorted(tables):
    if "unit" in table.lower():
        print(f"\n{table}")
        for col in inspector.get_columns(table):
            print(f"  {col['name']}: {col['type']}")

with engine.connect() as conn:
    print("\nELEMENTARY EXCHANGE COUNTS BY FLOW AND UNIT")
    rows = conn.execute(text("""
        SELECT
            e.flow_code,
            e.direction,
            e.unit_id,
            COUNT(*) AS exchange_count,
            COUNT(DISTINCT e.process_id) AS process_count,
            COUNT(*) FILTER (WHERE e.is_cutoff) AS cutoff_count
        FROM exchange e
        JOIN process p ON p.id = e.process_id
        JOIN dataset_version dv ON dv.id = p.dataset_version_id
        WHERE dv.label = :label
          AND e.is_elementary = TRUE
        GROUP BY e.flow_code, e.direction, e.unit_id
        ORDER BY e.flow_code, e.direction, e.unit_id
    """), {"label": "nexon-research-scenario-20261208-v3"}).mappings().all()

    print("GROUP COUNT:", len(rows))
    for row in rows:
        print(dict(row))

    print("\nREPRESENTATIVE ELEMENTARY EXCHANGES AND SOURCES")
    samples = conn.execute(text("""
        SELECT
            e.id AS exchange_id,
            e.flow_code,
            e.direction,
            e.amount,
            e.unit_id,
            e.is_cutoff,
            e.cutoff_reason,
            p.code AS process_code,
            p.name AS process_name,
            p.stage,
            p.gas_basis,
            p.gwp_set,
            s.citation_key,
            s.title AS source_title,
            es.role AS source_role,
            es.locator,
            es.reported_value,
            es.reported_unit,
            es.rejection_reason
        FROM exchange e
        JOIN process p ON p.id = e.process_id
        JOIN dataset_version dv ON dv.id = p.dataset_version_id
        LEFT JOIN exchange_source es ON es.exchange_id = e.id
        LEFT JOIN source s ON s.id = es.source_id
        WHERE dv.label = :label
          AND e.is_elementary = TRUE
        ORDER BY e.flow_code, p.stage, p.code
        LIMIT 80
    """), {"label": "nexon-research-scenario-20261208-v3"}).mappings().all()

    for row in samples:
        print(dict(row))

engine.dispose()
print("\nREAD-ONLY INSPECTION COMPLETE")
