-- MySQL migration for authenticated sale audit links.
-- Run only against the intended application database.

ALTER TABLE sales
  ADD COLUMN user_id INT NULL,
  ADD COLUMN sale_request_id INT NULL,
  ADD INDEX idx_sales_user (user_id),
  ADD INDEX idx_sales_sale_request (sale_request_id);

ALTER TABLE sales
  ADD CONSTRAINT fk_sales_user
    FOREIGN KEY (user_id) REFERENCES users(id);

ALTER TABLE sale_requests
  ADD COLUMN user_id INT NULL,
  ADD INDEX idx_sale_requests_user (user_id);

ALTER TABLE sale_requests
  ADD CONSTRAINT fk_sale_requests_user
    FOREIGN KEY (user_id) REFERENCES users(id);
