USE medistock_db;
ALTER TABLE sales
  ADD COLUMN user_id INT NULL,
  ADD COLUMN sale_request_id INT NULL,
  ADD INDEX idx_sales_user (user_id),
  ADD INDEX idx_sales_sale_request (sale_request_id),
  ADD CONSTRAINT fk_sales_user
    FOREIGN KEY (user_id) REFERENCES users(id),
  ADD CONSTRAINT fk_sales_sale_request
    FOREIGN KEY (sale_request_id) REFERENCES sale_requests(id);

ALTER TABLE sale_requests
  ADD COLUMN user_id INT NULL,
  ADD INDEX idx_sale_requests_user (user_id),
  ADD CONSTRAINT fk_sale_requests_user
    FOREIGN KEY (user_id) REFERENCES users(id);