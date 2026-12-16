ALTER TABLE borrow_request
  ADD COLUMN pending_slot TINYINT
    GENERATED ALWAYS AS (IF(request_status = 'pending_approval', 1, NULL)) STORED,
  ADD UNIQUE KEY uq_request_project_pending (project_id, pending_slot);
