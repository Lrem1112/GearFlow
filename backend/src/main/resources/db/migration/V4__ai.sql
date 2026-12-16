-- Assignment 3 Part III: AI suggestion gateway call log and per-account daily quota ledger.
-- Only real model attempts are recorded; the deterministic planner path writes nothing.

CREATE TABLE ai_call_log (
  call_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id VARCHAR(64) NOT NULL,
  model VARCHAR(64) NOT NULL,
  outcome ENUM('pending','success','timeout','error') NOT NULL,
  http_status INT NULL,
  latency_ms INT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  FOREIGN KEY(user_id) REFERENCES account(user_id),
  INDEX idx_ai_call_user_time (user_id, created_at)
) ENGINE=InnoDB;
