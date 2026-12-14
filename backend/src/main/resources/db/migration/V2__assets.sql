CREATE TABLE equipment_type (
 type_id VARCHAR(64) PRIMARY KEY,
 category_code ENUM('CAM','LEN','BAT','LGT','AUD','SUP','DAT') NOT NULL,
 name VARCHAR(120) NOT NULL, brand VARCHAR(100) NOT NULL, model VARCHAR(100) NOT NULL,
 fixed_category_attributes JSON NOT NULL,
 structured_specs JSON,
 spec_schema_version INT NOT NULL DEFAULT 1,
 spec_revision INT NOT NULL DEFAULT 1
);
CREATE TABLE equipment_instance (
 instance_id CHAR(36) PRIMARY KEY,
 asset_code VARCHAR(64) NOT NULL UNIQUE,
 type_id VARCHAR(64) NOT NULL,
 physical_status ENUM('available','in_use','awaiting_inspection','under_repair','retired') NOT NULL DEFAULT 'available',
 storage_location VARCHAR(200) NOT NULL,
 `condition` VARCHAR(200) NOT NULL,
 serial_number VARCHAR(128) NOT NULL UNIQUE,
 commissioned_at DATE NOT NULL,
 note TEXT NOT NULL,
 version INT NOT NULL DEFAULT 1,
 baseline_id CHAR(36),
 FOREIGN KEY(type_id) REFERENCES equipment_type(type_id)
);
CREATE TABLE accessory (
 accessory_id CHAR(36) PRIMARY KEY,
 instance_id CHAR(36) NOT NULL,
 name VARCHAR(100) NOT NULL,
 unit VARCHAR(32) NOT NULL,
 expected_qty INT NOT NULL CHECK (expected_qty > 0),
 FOREIGN KEY(instance_id) REFERENCES equipment_instance(instance_id)
);
CREATE TABLE asset_evidence (
 evidence_id CHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL,
 purpose ENUM('baseline','damage_closeup') NOT NULL,
 media_type VARCHAR(32) NOT NULL, uploaded_at DATETIME(3) NOT NULL,
 target_id CHAR(36), FOREIGN KEY(target_id) REFERENCES equipment_instance(instance_id),
 FOREIGN KEY(owner_id) REFERENCES account(user_id)
);
ALTER TABLE equipment_instance ADD FOREIGN KEY(baseline_id) REFERENCES asset_evidence(evidence_id);

CREATE TABLE asset_command (
 actor_id VARCHAR(64) NOT NULL, action VARCHAR(48) NOT NULL, operation_id CHAR(36) NOT NULL,
 fingerprint CHAR(64) NOT NULL, result JSON, created_at DATETIME(3) DEFAULT CURRENT_TIMESTAMP(3),
 PRIMARY KEY(actor_id,action,operation_id)
);
CREATE TABLE asset_audit (
 audit_id BIGINT AUTO_INCREMENT PRIMARY KEY,
 actor_id VARCHAR(64) NOT NULL, action VARCHAR(48) NOT NULL,
 target_id VARCHAR(64) NOT NULL, payload JSON NOT NULL,
 occurred_at DATETIME(3) DEFAULT CURRENT_TIMESTAMP(3), INDEX(target_id)
);

-- The approval module writes this reservation in the same transaction as approval.
CREATE TABLE reservation (
 reservation_id VARCHAR(64) PRIMARY KEY, line_id VARCHAR(64) NOT NULL UNIQUE,
 instance_id CHAR(36) NOT NULL, project_id VARCHAR(64) NOT NULL,
 project_code VARCHAR(64) NOT NULL, project_name VARCHAR(200) NOT NULL,
 lead_id VARCHAR(64) NOT NULL, planned_start DATE NOT NULL, planned_end DATE NOT NULL,
 status ENUM('valid','checked_out','released') NOT NULL DEFAULT 'valid',
 CHECK(planned_start <= planned_end),
 FOREIGN KEY(instance_id) REFERENCES equipment_instance(instance_id),
 INDEX(instance_id,status,planned_end)
);
CREATE TABLE reservation_disruption (
 disruption_id CHAR(36) PRIMARY KEY,
 reservation_id VARCHAR(64) NOT NULL,
 trigger_event_type ENUM('damage_inspection','internal_damage','scrap','retire','loss') NOT NULL,
 reason TEXT NOT NULL,
 status ENUM('open','recovered','cancelled') NOT NULL DEFAULT 'open',
 created_at DATETIME(3) DEFAULT CURRENT_TIMESTAMP(3),
 resolved_by VARCHAR(64), resolved_at DATETIME(3), resolution_note TEXT,
 open_id VARCHAR(64) GENERATED ALWAYS AS (IF(status='open',reservation_id,NULL)) STORED UNIQUE,
 FOREIGN KEY(reservation_id) REFERENCES reservation(reservation_id)
);
CREATE VIEW disruption_inbox AS
 SELECT r.lead_id AS user_id,'reservation_disrupted' AS kind,d.disruption_id,r.project_id,r.line_id,d.created_at
 FROM reservation_disruption d JOIN reservation r USING(reservation_id)
 WHERE d.status='open' AND r.status='valid';
