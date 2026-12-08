-- Seed only the planned production compact-SUV pairs after taxonomy.
BEGIN;
SET search_path = mobius, public;

INSERT INTO category_profile_production
    (subcategory_code, powertrain_code, required_parameters, required_specifications)
VALUES
    ('CAR_COMPACT_SUV', 'ICE_PETROL',
     ARRAY['fe_test','k_rw','ef_fuel','ncv','density'],
     ARRAY['kerb_weight_kg','arai_fuel_efficiency_kmpl']),
    ('CAR_COMPACT_SUV', 'BEV',
     ARRAY['grid_ef','eta_batt','eta_chg','lambda_td'],
     ARRAY['kerb_weight_kg','battery_capacity_kwh','battery_pack_mass_kg'])
ON CONFLICT DO NOTHING;

-- The legacy publication guard still requires a general category profile.
-- These match the synthetic fixture requirements; production specifications
-- stay in the separate table above.
INSERT INTO category_profile
    (subcategory_code, powertrain_code, required_parameters)
VALUES
    ('CAR_COMPACT_SUV', 'ICE_PETROL',
     ARRAY['fe_test','k_rw','ef_fuel','ncv','density']),
    ('CAR_COMPACT_SUV', 'BEV',
     ARRAY['grid_ef','eta_batt','eta_chg','lambda_td','battery_ef'])
ON CONFLICT DO NOTHING;

COMMIT;
