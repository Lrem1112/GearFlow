-- Assignment 3 Part III: project, request, review, handover and inspection workflow.
-- Builds on V1 (identity) and V2 (assets). Field names follow the #36 OpenAPI contract.

CREATE TABLE project (
  project_id VARCHAR(64) PRIMARY KEY,
  project_code VARCHAR(64) NOT NULL UNIQUE,
  name VARCHAR(120) NOT NULL,
  creator_id VARCHAR(64) NOT NULL,
  equipment_lead_id VARCHAR(64) NOT NULL,
  planned_start DATE NOT NULL,
  planned_end DATE NOT NULL,
  project_status ENUM('draft','pending_approval','rejected','active','completed','archived') NOT NULL DEFAULT 'draft',
  description TEXT NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  FOREIGN KEY(creator_id) REFERENCES account(user_id),
  FOREIGN KEY(equipment_lead_id) REFERENCES account(user_id),
  CHECK(planned_start <= planned_end)
) ENGINE=InnoDB;

CREATE TABLE project_member (
  project_id VARCHAR(64) NOT NULL,
  user_id VARCHAR(64) NOT NULL,
  member_role ENUM('lead','participant') NOT NULL,
  PRIMARY KEY(project_id,user_id),
  FOREIGN KEY(project_id) REFERENCES project(project_id),
  FOREIGN KEY(user_id) REFERENCES account(user_id),
  INDEX(user_id)
) ENGINE=InnoDB;

CREATE TABLE borrow_request (
  request_id VARCHAR(64) PRIMARY KEY,
  project_id VARCHAR(64) NOT NULL,
  request_type ENUM('initial','supplement') NOT NULL,
  request_status ENUM('draft','pending_approval','approved','rejected','cancelled','in_progress','completed') NOT NULL,
  submitted_by VARCHAR(64) NOT NULL,
  submitted_at DATETIME(3) NULL,
  approved_by VARCHAR(64) NULL,
  decided_at DATETIME(3) NULL,
  reject_reason TEXT NULL,
  version INT NOT NULL DEFAULT 1,
  note TEXT NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  FOREIGN KEY(project_id) REFERENCES project(project_id),
  FOREIGN KEY(submitted_by) REFERENCES account(user_id),
  INDEX(project_id,request_status)
) ENGINE=InnoDB;

CREATE TABLE borrow_line (
  line_id VARCHAR(64) PRIMARY KEY,
  request_id VARCHAR(64) NOT NULL,
  instance_id CHAR(36) NOT NULL,
  planned_start DATE NOT NULL,
  planned_end DATE NOT NULL,
  line_status ENUM('pending_review','awaiting_confirmation','ready_for_checkout','checked_out','awaiting_inspection','inspected','rejected','cancelled','closed_lost') NOT NULL DEFAULT 'pending_review',
  review_result ENUM('unreviewed','passed') NOT NULL DEFAULT 'unreviewed',
  lead_confirmation ENUM('not_applicable','pending','accepted','rejected') NOT NULL DEFAULT 'not_applicable',
  revision INT NOT NULL DEFAULT 1,
  previous_instance_id CHAR(36) NULL,
  previous_planned_start DATE NULL,
  previous_planned_end DATE NULL,
  change_reason TEXT NULL,
  return_id VARCHAR(64) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  FOREIGN KEY(request_id) REFERENCES borrow_request(request_id),
  FOREIGN KEY(instance_id) REFERENCES equipment_instance(instance_id),
  INDEX(request_id),
  INDEX(instance_id,planned_start,planned_end),
  CHECK(planned_start <= planned_end)
) ENGINE=InnoDB;

CREATE TABLE lead_confirmation (
  confirmation_id VARCHAR(64) PRIMARY KEY,
  line_id VARCHAR(64) NOT NULL,
  line_revision INT NOT NULL,
  decision ENUM('accepted','rejected') NOT NULL,
  decided_by VARCHAR(64) NOT NULL,
  decided_at DATETIME(3) NOT NULL,
  note TEXT NOT NULL,
  -- No FK on line_id: confirmation history must survive CR-05 line replacement.
  FOREIGN KEY(decided_by) REFERENCES account(user_id),
  INDEX(line_id)
) ENGINE=InnoDB;

CREATE TABLE handover_record (
  record_id VARCHAR(64) PRIMARY KEY,
  line_id VARCHAR(64) NOT NULL,
  kind ENUM('checkout','receive') NOT NULL,
  operator_id VARCHAR(64) NOT NULL,
  occurred_at DATETIME(3) NOT NULL,
  location_description TEXT NULL,
  note TEXT NULL,
  FOREIGN KEY(line_id) REFERENCES borrow_line(line_id),
  FOREIGN KEY(operator_id) REFERENCES account(user_id),
  INDEX(line_id,kind)
) ENGINE=InnoDB;

CREATE TABLE handover_evidence (
  record_id VARCHAR(64) NOT NULL,
  evidence_id CHAR(36) NOT NULL,
  PRIMARY KEY(record_id,evidence_id),
  FOREIGN KEY(record_id) REFERENCES handover_record(record_id),
  FOREIGN KEY(evidence_id) REFERENCES asset_evidence(evidence_id)
) ENGINE=InnoDB;

CREATE TABLE accessory_snapshot (
  snapshot_id VARCHAR(64) PRIMARY KEY,
  line_id VARCHAR(64) NOT NULL,
  accessory_id CHAR(36) NOT NULL,
  name VARCHAR(100) NOT NULL,
  unit VARCHAR(32) NOT NULL,
  expected_qty INT NOT NULL,
  actual_qty INT NOT NULL,
  note TEXT NOT NULL,
  FOREIGN KEY(line_id) REFERENCES borrow_line(line_id),
  INDEX(line_id)
) ENGINE=InnoDB;

CREATE TABLE return_declaration (
  return_id VARCHAR(64) PRIMARY KEY,
  project_id VARCHAR(64) NOT NULL,
  submitted_by VARCHAR(64) NOT NULL,
  submitted_at DATETIME(3) NOT NULL,
  location_description TEXT NULL,
  evidence_ids JSON NOT NULL,
  is_early BOOLEAN NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id),
  FOREIGN KEY(submitted_by) REFERENCES account(user_id)
) ENGINE=InnoDB;

CREATE TABLE return_declaration_line (
  return_id VARCHAR(64) NOT NULL,
  line_id VARCHAR(64) NOT NULL,
  PRIMARY KEY(return_id,line_id),
  FOREIGN KEY(return_id) REFERENCES return_declaration(return_id),
  FOREIGN KEY(line_id) REFERENCES borrow_line(line_id)
) ENGINE=InnoDB;

CREATE TABLE inspection_record (
  inspection_id VARCHAR(64) PRIMARY KEY,
  line_id VARCHAR(64) NOT NULL,
  result ENUM('intact','abnormal') NOT NULL,
  inspector_id VARCHAR(64) NOT NULL,
  inspected_at DATETIME(3) NOT NULL,
  version INT NOT NULL DEFAULT 1,
  is_current BOOLEAN NOT NULL DEFAULT TRUE,
  previous_inspection_id VARCHAR(64) NULL,
  note TEXT NOT NULL,
  missing_items JSON NOT NULL,
  damage JSON NULL,
  evidence_ids JSON NOT NULL,
  amended_at DATETIME(3) NULL,
  amended_by VARCHAR(64) NULL,
  amend_reason TEXT NULL,
  supplement_evidence_ids JSON NULL,
  current_line_id VARCHAR(64) GENERATED ALWAYS AS (IF(is_current,line_id,NULL)) STORED UNIQUE,
  FOREIGN KEY(line_id) REFERENCES borrow_line(line_id),
  FOREIGN KEY(inspector_id) REFERENCES account(user_id),
  INDEX(line_id,is_current)
) ENGINE=InnoDB;

CREATE TABLE loss_closure (
  closure_id VARCHAR(64) PRIMARY KEY,
  line_id VARCHAR(64) NOT NULL,
  reason TEXT NOT NULL,
  admin_id VARCHAR(64) NOT NULL,
  lead_id VARCHAR(64) NOT NULL,
  status ENUM('pending','confirmed','rejected') NOT NULL DEFAULT 'pending',
  confirmed_at DATETIME(3) NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  pending_line_id VARCHAR(64) GENERATED ALWAYS AS (IF(status='pending',line_id,NULL)) STORED UNIQUE,
  FOREIGN KEY(line_id) REFERENCES borrow_line(line_id),
  FOREIGN KEY(admin_id) REFERENCES account(user_id),
  FOREIGN KEY(lead_id) REFERENCES account(user_id),
  INDEX(line_id,status)
) ENGINE=InnoDB;

CREATE TABLE emergency_swap (
  swap_id VARCHAR(64) PRIMARY KEY,
  project_id VARCHAR(64) NOT NULL,
  faulty_line_id VARCHAR(64) NOT NULL,
  faulty_instance_id CHAR(36) NOT NULL,
  spare_line_id VARCHAR(64) NOT NULL,
  spare_instance_id CHAR(36) NOT NULL,
  operator_id VARCHAR(64) NOT NULL,
  fault_reason TEXT NOT NULL,
  occurred_at DATETIME(3) NOT NULL,
  FOREIGN KEY(project_id) REFERENCES project(project_id),
  FOREIGN KEY(faulty_line_id) REFERENCES borrow_line(line_id),
  FOREIGN KEY(spare_line_id) REFERENCES borrow_line(line_id),
  FOREIGN KEY(operator_id) REFERENCES account(user_id)
) ENGINE=InnoDB;

CREATE TABLE id_sequence (
  name VARCHAR(16) PRIMARY KEY,
  seq_value INT NOT NULL
) ENGINE=InnoDB;

INSERT INTO id_sequence(name,seq_value) VALUES
('PRJ',0),('REQ',0),('LINE',0),('RES',0),('HND',0),('RET',0),
('INS',0),('LOS',0),('DSP',0),('SWP',0),('CONF',0),('SNAP',0),('DMG',0);

-- Evidence becomes polymorphic: handover and inspection photos must be bindable
-- to targets other than an equipment instance (#36 Evidence.target_type).
ALTER TABLE asset_evidence MODIFY COLUMN purpose
  ENUM('baseline','handover_general','inspection_general','damage_closeup') NOT NULL;

ALTER TABLE asset_evidence ADD COLUMN target_type
  ENUM('instance','handover','damage','inspection') NULL AFTER media_type;

UPDATE asset_evidence SET target_type='instance' WHERE target_id IS NOT NULL;

SET @fk_name := (
  SELECT CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE
  WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='asset_evidence'
    AND COLUMN_NAME='target_id' AND REFERENCED_TABLE_NAME='equipment_instance'
  LIMIT 1
);
SET @drop_sql := IF(@fk_name IS NULL, 'DO 0',
  CONCAT('ALTER TABLE asset_evidence DROP FOREIGN KEY `', @fk_name, '`'));
PREPARE gearflow_drop_fk FROM @drop_sql;
EXECUTE gearflow_drop_fk;
DEALLOCATE PREPARE gearflow_drop_fk;
