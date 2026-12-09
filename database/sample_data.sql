-- DEMONSTRATION DATA ONLY
USE pharmacy_management;

INSERT INTO medicines (name, category, manufacturer, description, unit, purchase_price, selling_price, reorder_level)
VALUES
('Paracetamol 500mg', 'Pain Relief', 'HealthCare Pharma', 'Demonstration analgesic and fever medicine', 'tablets', 20.00, 30.00, 50),
('Amoxicillin 250mg', 'Antibiotic', 'MedLife Labs', 'Demonstration antibiotic medicine', 'capsules', 45.00, 65.00, 25),
('Cetirizine 10mg', 'Antihistamine', 'AllergyCare', 'Demonstration allergy medicine', 'tablets', 18.00, 28.00, 20),
('Vitamin C 500mg', 'Supplement', 'NutriWell', 'Demonstration vitamin supplement', 'tablets', 25.00, 40.00, 30)
ON DUPLICATE KEY UPDATE name = VALUES(name);

INSERT INTO batches (medicine_id, batch_number, manufacturing_date, expiry_date, quantity_received, available_quantity, purchase_price)
SELECT id, 'MS-PARA-001', '2026-01-01', '2027-02-28', 500, 420, 20.00 FROM medicines WHERE name='Paracetamol 500mg'
ON DUPLICATE KEY UPDATE batch_number = VALUES(batch_number);

INSERT INTO batches (medicine_id, batch_number, manufacturing_date, expiry_date, quantity_received, available_quantity, purchase_price)
SELECT id, 'MS-AMOX-001', '2025-10-01', '2026-12-31', 300, 85, 45.00 FROM medicines WHERE name='Amoxicillin 250mg'
ON DUPLICATE KEY UPDATE batch_number = VALUES(batch_number);

INSERT INTO batches (medicine_id, batch_number, manufacturing_date, expiry_date, quantity_received, available_quantity, purchase_price)
SELECT id, 'MS-CETI-001', '2025-09-01', '2027-01-31', 250, 180, 18.00 FROM medicines WHERE name='Cetirizine 10mg'
ON DUPLICATE KEY UPDATE batch_number = VALUES(batch_number);

INSERT INTO batches (medicine_id, batch_number, manufacturing_date, expiry_date, quantity_received, available_quantity, purchase_price)
SELECT id, 'MS-VITC-001', '2026-02-01', '2027-05-31', 400, 340, 25.00 FROM medicines WHERE name='Vitamin C 500mg'
ON DUPLICATE KEY UPDATE batch_number = VALUES(batch_number);
