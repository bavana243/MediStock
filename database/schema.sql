CREATE DATABASE IF NOT EXISTS medistock_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE medistock_db;

CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(80) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  full_name VARCHAR(120) NOT NULL,
  role VARCHAR(30) NOT NULL DEFAULT 'administrator',
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_users_active (is_active)
);

CREATE TABLE IF NOT EXISTS medicines (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(160) NOT NULL UNIQUE,
  category VARCHAR(80) NOT NULL,
  manufacturer VARCHAR(160) NOT NULL,
  description TEXT NULL,
  unit VARCHAR(30) NOT NULL DEFAULT 'tablets',
  purchase_price DECIMAL(10,2) NOT NULL,
  selling_price DECIMAL(10,2) NOT NULL,
  reorder_level INT NOT NULL DEFAULT 10,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_medicines_category (category),
  INDEX idx_medicines_name (name)
);

CREATE TABLE IF NOT EXISTS batches (
  id INT AUTO_INCREMENT PRIMARY KEY,
  medicine_id INT NOT NULL,
  batch_number VARCHAR(80) NOT NULL UNIQUE,
  manufacturing_date DATE NOT NULL,
  expiry_date DATE NOT NULL,
  quantity_received INT NOT NULL,
  available_quantity INT NOT NULL,
  purchase_price DECIMAL(10,2) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_batches_medicine FOREIGN KEY (medicine_id) REFERENCES medicines(id),
  INDEX idx_batches_expiry (expiry_date),
  INDEX idx_batches_medicine_expiry (medicine_id, expiry_date)
);

CREATE TABLE IF NOT EXISTS sale_requests (
  id INT AUTO_INCREMENT PRIMARY KEY,
  request_token VARCHAR(128) NOT NULL UNIQUE,
  user_id INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_sale_requests_user FOREIGN KEY (user_id) REFERENCES users(id),
  INDEX idx_sale_requests_user (user_id)
);

CREATE TABLE IF NOT EXISTS sales (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL,
  sale_request_id INT NULL,
  medicine_id INT NOT NULL,
  batch_id INT NOT NULL,
  quantity INT NOT NULL,
  unit_price DECIMAL(10,2) NOT NULL,
  total_amount DECIMAL(12,2) NOT NULL,
  sale_date DATE NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_sales_user FOREIGN KEY (user_id) REFERENCES users(id),
  CONSTRAINT fk_sales_sale_request FOREIGN KEY (sale_request_id) REFERENCES sale_requests(id),
  CONSTRAINT fk_sales_medicine FOREIGN KEY (medicine_id) REFERENCES medicines(id),
  CONSTRAINT fk_sales_batch FOREIGN KEY (batch_id) REFERENCES batches(id),
  INDEX idx_sales_medicine_date (medicine_id, sale_date),
  INDEX idx_sales_date (sale_date),
  INDEX idx_sales_user (user_id),
  INDEX idx_sales_sale_request (sale_request_id)
);

CREATE TABLE IF NOT EXISTS stock_movements (
  id INT AUTO_INCREMENT PRIMARY KEY,
  medicine_id INT NOT NULL,
  batch_id INT NULL,
  movement_type VARCHAR(30) NOT NULL,
  quantity INT NOT NULL,
  reference VARCHAR(120) NULL,
  notes VARCHAR(255) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_movements_medicine FOREIGN KEY (medicine_id) REFERENCES medicines(id),
  CONSTRAINT fk_movements_batch FOREIGN KEY (batch_id) REFERENCES batches(id),
  INDEX idx_movements_medicine (medicine_id),
  INDEX idx_movements_created (created_at)
);
