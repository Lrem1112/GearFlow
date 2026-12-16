/**
 * GearFlow domain entities — mirrors the 15 classes of a3 (M01) with snake_case
 * fields, plus the read models the mock API returns to screens.
 *
 * Rules:
 * - Entity values stay in English snake_case; Chinese labels live in labels.ts.
 * - Physical status, line status, request status, project status and reservation
 *   status are recorded separately (a3 §8 invariant 1). Never collapse them.
 * - Fields marked "projection" are UI read-model additions, not new domain facts.
 */

export const DEMO_TODAY = '2026-11-18'
export const DEMO_TIMEZONE = 'Asia/Shanghai'

export type SystemRole = 'system_admin' | 'equipment_manager' | 'member'
export type ProjectMemberRole = 'lead' | 'participant'
export type ProjectStatus =
  | 'draft'
  | 'pending_approval'
  | 'rejected'
  | 'active'
  | 'completed'
  | 'archived'

export type CategoryCode = 'CAM' | 'LEN' | 'LGT' | 'AUD' | 'SUP' | 'BAT' | 'DAT'

export type PhysicalStatus =
  | 'available'
  | 'in_use'
  | 'awaiting_inspection'
  | 'under_repair'
  | 'retired'

export type RequestType = 'initial' | 'supplement'
export type RequestStatus =
  | 'draft'
  | 'pending_approval'
  | 'approved'
  | 'rejected'
  | 'cancelled'
  | 'in_progress'
  | 'completed'

export type LineStatus =
  | 'pending_review'
  | 'awaiting_confirmation'
  | 'ready_for_checkout'
  | 'checked_out'
  | 'awaiting_inspection'
  | 'inspected'
  | 'rejected'
  | 'cancelled'
  | 'closed_lost'

export type ReviewResult = 'unreviewed' | 'passed'
export type LeadConfirmationState = 'not_applicable' | 'pending' | 'accepted' | 'rejected'
export type LeadDecision = 'accepted' | 'rejected'
export type ReservationStatus = 'valid' | 'checked_out' | 'released'
export type HandoverKind = 'checkout' | 'receive'
export type InspectionResult = 'intact' | 'abnormal'
export type DamageSeverity = 'minor' | 'moderate' | 'severe'
export type ResponsibilityKind = 'user' | 'no_fault'
/**
 * 'inspection_general' is the intact-return counterpart of 'handover_general'
 * (one overall photo for a return inspection). 'handover_general' stays valid for
 * existing seed rows and handover photos; screens must not migrate old records.
 */
export type EvidencePurpose =
  | 'baseline'
  | 'handover_general'
  | 'inspection_general'
  | 'damage_closeup'
export type EvidenceUploadStatus = 'uploaded' | 'failed'
export type EvidenceTargetType = 'instance' | 'handover' | 'damage' | 'inspection'
export type AuditAction =
  | 'create_project'
  | 'submit'
  | 'submit_supplement'
  | 'update_pending_request'
  | 'resubmit'
  | 'record_review'
  | 'batch_review'
  | 'propose_change'
  | 'confirm_change'
  | 'approve'
  | 'reject'
  | 'cancel_line'
  | 'checkout'
  | 'emergency_swap'
  | 'receive'
  | 'declare_return'
  | 'initiate_early_return'
  | 'accept_early_return'
  | 'inspect'
  | 'amend_inspection'
  | 'close_loss'
  | 'mark_completed'
  | 'archive'
  | 'create_asset'
  | 'update_baseline'
  | 'report_internal_damage'
  | 'mark_affected'
  | 'review_recovery'
  | 'upsert_accessory'
  | 'delete_accessory'
  | 'update_type_specs'
  | 'reopen_draft'
  | 'complete_repair'
  | 'retire_device'
  | 'create_account'
  | 'update_account'
export type InboxKind = 'change_confirmation' | 'loss_confirmation' | 'reservation_disrupted'
export type InboxStatus = 'pending' | 'handled'
export type DisruptionStatus = 'open' | 'recovered' | 'cancelled'
export type DisruptionTriggerType =
  | 'damage_inspection'
  | 'internal_damage'
  | 'scrap'
  | 'retire'
  | 'loss'
export type CompatibilityStatus = 'match' | 'mismatch' | 'unknown'
export type RetireKind = 'damage_scrap' | 'obsolete'
export type AdminTodoKind =
  | 'pending_approval'
  | 'checkout_today'
  | 'awaiting_inspection'
  | 'overdue_return'

/* ------------------------------------------------------------------ *
 * 15 domain classes
 * ------------------------------------------------------------------ */

export interface User {
  user_id: string
  /** Login account, accepted by the P0 form together with user_id. */
  account: string
  display_name: string
  system_role: SystemRole
  enabled: boolean
  last_login_at: string | null
}

export interface Project {
  project_id: string
  /** PRJ-0001: stable, unique, used in routes and verbal reference. */
  project_code: string
  name: string
  creator_id: string
  equipment_lead_id: string
  planned_start: string
  planned_end: string
  project_status: ProjectStatus
  description: string
  created_at: string
}

export interface ProjectMember {
  project_id: string
  user_id: string
  member_role: ProjectMemberRole
}

export interface VideoMode {
  width_px: number
  height_px: number
  fps: number
}

export interface CameraSpecs {
  kind: 'CAM'
  lens_mount: string | null
  battery_model: string | null
  video_modes: VideoMode[]
  video_modes_complete: boolean
  max_resolution?: string | null
  sensor_format?: string | null
}

export interface LensSpecs {
  kind: 'LEN'
  mount: string | null
  focal_length?: string | null
  max_aperture?: string | null
  is_zoom?: boolean | null
}

export interface BatterySpecs {
  kind: 'BAT'
  battery_model: string | null
  capacity_mah?: number | null
  voltage_v?: number | null
}

export interface GenericCategorySpecs {
  kind: 'LGT' | 'AUD' | 'SUP' | 'DAT'
  fields: Record<string, string | number | boolean | null>
}

export type CategorySpecs = CameraSpecs | LensSpecs | BatterySpecs | GenericCategorySpecs

export interface CompatibilityResult {
  status: CompatibilityStatus
  rule_id: string
  compared_fields: string[]
  reason: string
  spec_revision: number
}

export interface EquipmentType {
  type_id: string
  category_code: CategoryCode
  name: string
  brand: string
  model: string
  /** Fixed category attributes (SRS §5.6.1); rendered by P2 only. */
  fixed_category_attributes: Record<string, string>
  /** Structured SPU capability specs (CR-17 / ISSUE-21). */
  structured_specs?: CategorySpecs | null
  spec_schema_version?: number
  spec_revision?: number
}

export interface EquipmentInstance {
  instance_id: string
  /** CAM-0001: lifetime-unique asset code, never reused after retirement. */
  asset_code: string
  type_id: string
  physical_status: PhysicalStatus
  storage_location: string
  condition: string
  serial_number: string
  commissioned_at: string
  note: string
}

export interface BorrowRequest {
  request_id: string
  project_id: string
  request_type: RequestType
  request_status: RequestStatus
  submitted_by: string
  submitted_at: string | null
  approved_by: string | null
  decided_at: string | null
  reject_reason: string | null
  /** Request-level concurrency version, compared on approve (a3 §3.3). */
  version: number
  note: string
}

export interface BorrowLine {
  line_id: string
  request_id: string
  instance_id: string
  planned_start: string
  planned_end: string
  line_status: LineStatus
  review_result: ReviewResult
  lead_confirmation: LeadConfirmationState
  /** Line revision; any demand-affecting change invalidates review and confirmation. */
  revision: number
  /** projection: the instance before the latest admin reallocation, for P8 comparison. */
  previous_instance_id: string | null
  previous_planned_start: string | null
  previous_planned_end: string | null
  change_reason: string | null
  /** Set when the lead submits this device in a return declaration; P9 receives it. */
  return_id: string | null
  created_at: string
}

export interface LeadConfirmation {
  confirmation_id: string
  line_id: string
  /** Must equal the line revision it confirms; older confirmations never satisfy a gate. */
  line_revision: number
  decision: LeadDecision
  confirmed_by: string
  confirmed_at: string
  note: string
}

export interface Reservation {
  reservation_id: string
  line_id: string
  instance_id: string
  start_date: string
  end_date: string
  reservation_status: ReservationStatus
}

/**
 * A lead's return submission: one location/photo for a set of checked-out devices.
 * It replaces the old per-device "early return" flag — one entry point, batch-level
 * evidence, and no acceptance step before the warehouse receives the devices.
 */
export interface ReturnDeclaration {
  return_id: string
  project_id: string
  submitted_by: string
  submitted_at: string
  /** Overall photo(s) or a location, exactly one of the two is required. */
  location_description: string | null
  evidence_ids: string[]
  line_ids: string[]
  /** True when submitted before every line's planned_end. */
  is_early: boolean
}

/** Attached accessory of one device instance (a3 #19): never booked on its own. */
export interface AccessoryItem {
  accessory_id: string
  instance_id: string
  name: string
  unit: string
  expected_qty: number
}

/** One accessory line of a handover: expected vs actually counted. */
export interface AccessoryCheckSnapshot {
  snapshot_id: string
  line_id: string
  accessory_id: string
  name: string
  unit: string
  expected_qty: number
  actual_qty: number
  note: string
}

/** One accessory missing at return time, as recorded by the inspection. */
export interface MissingItem {
  accessory_id: string
  name: string
  unit: string
  expected_qty: number
  actual_qty: number
}

export interface HandoverRecord {
  record_id: string
  line_id: string
  kind: HandoverKind
  operator_id: string
  occurred_at: string
  location_description: string | null
  /** First overall photo, kept for older readers; full set lives in evidence_ids. */
  evidence_id: string | null
  /** projection: every overall photo bound to this handover (one batch can bind several). */
  evidence_ids?: string[]
  /** Difference note accepted at handover time (05 Flow 3 「备注缺失项」). */
  note?: string | null
  /** Frozen accessory list taken at checkout (a3 #19): the return baseline, immune to ledger edits. */
  accessory_checks?: AccessoryCheckSnapshot[]
}

export interface InspectionRecord {
  inspection_id: string
  line_id: string
  result: InspectionResult
  inspector_id: string
  inspected_at: string
  version: number
  is_current: boolean
  previous_inspection_id: string | null
  note: string
  /** Accessories short at return time; independent of `result` so damage + missing can co-exist. */
  missing_items: MissingItem[]
  /** ISSUE-06 amendment metadata; never alters `result` or `severity`. */
  amended_at?: string | null
  amended_by?: string | null
  amend_reason?: string | null
  supplement_evidence_ids?: string[]
}

export interface ReservationDisruption {
  disruption_id: string
  reservation_id: string
  line_id: string
  instance_id: string
  project_id: string
  project_code: string
  project_name: string
  planned_start: string
  planned_end: string
  trigger_event_type: DisruptionTriggerType
  reason: string
  status: DisruptionStatus
  created_at: string
  resolved_by: string | null
  resolved_at: string | null
  resolution_note: string | null
}

export interface EmergencySwapRecord {
  swap_id: string
  project_id: string
  faulty_line_id: string
  faulty_instance_id: string
  spare_line_id: string
  spare_instance_id: string
  operator_id: string
  fault_reason: string
  occurred_at: string
}

export interface DamageRecord {
  damage_id: string
  inspection_id: string
  severity: DamageSeverity
  description: string
  responsibility_kind: ResponsibilityKind
  /** Required when responsibility_kind = 'user'; null for no_fault. */
  responsible_user_id: string | null
  created_at: string
}

export interface LossClosure {
  closure_id: string
  line_id: string
  reason: string
  admin_id: string
  lead_id: string
  /** null while the lead has not answered; the line stays 已出库 until confirmed. */
  confirmed_at: string | null
  status: 'pending' | 'confirmed' | 'rejected'
}

export interface Evidence {
  evidence_id: string
  purpose: EvidencePurpose
  upload_status: EvidenceUploadStatus
  /** Storage reference, not a public URL (a3 §2.3). */
  object_reference: string
  /** Null while uploaded but not yet bound inside a business transaction (a3 §2.3). */
  target_type: EvidenceTargetType | null
  target_id: string | null
  uploaded_at: string
}

export interface AuditEntry {
  audit_id: string
  actor_id: string
  action: AuditAction
  target_type: string
  target_id: string
  occurred_at: string
  note: string
}

/* ------------------------------------------------------------------ *
 * Read models returned by the mock API (not new domain facts)
 * ------------------------------------------------------------------ */

export interface AssetView extends EquipmentInstance {
  type_name: string
  category_code: CategoryCode
  fixed_category_attributes: Record<string, string>
  structured_specs?: CategorySpecs | null
  spec_revision?: number
}

export interface ProjectMemberView extends ProjectMember {
  display_name: string
  system_role: SystemRole
}

export interface ConflictInfo {
  instance_id: string
  project_id: string
  project_name: string
  start_date: string
  end_date: string
  /** 'reservation' = an approved occupation; 'request' = another line of the same pending request. */
  kind: 'reservation' | 'request'
}

export interface GateItem {
  key: string
  label: string
  ok: boolean
  detail: string
}

export interface BatchGate {
  ok: boolean
  version: number
  items: GateItem[]
}

/** projection: the line's own reservation, so screens can pre-check the checkout gate. */
export interface ReservationView {
  reservation_id: string
  start_date: string
  end_date: string
  reservation_status: ReservationStatus
}

/** projection: one handover record as the screen reads it (operator resolved, photos resolved). */
export interface LineHandoverView {
  record_id: string
  kind: HandoverKind
  operator_name: string
  occurred_at: string
  location_description: string | null
  note: string | null
  evidence: Array<{ evidence_id: string; object_reference: string }>
}

/** projection: a declaration with its photos resolved for display. */
export interface ReturnDeclarationView extends ReturnDeclaration {
  evidence: Array<{ evidence_id: string; object_reference: string }>
}

export interface BorrowLineView extends BorrowLine {
  asset: AssetView
  lead_name: string | null
  conflicts: ConflictInfo[]
  /** projection: newest handover records first (checkout / receive). */
  handovers: LineHandoverView[]
  /** projection: null when the line has no reservation at all. */
  reservation: ReservationView | null
  /** projection: the lead's return declaration this line belongs to, if any. */
  return_declaration: ReturnDeclarationView | null
  /** projection: attached accessories of this instance (a3 #19), empty when none. */
  accessories: AccessoryItem[]
  /** projection: open/resolved reservation disruption record (ISSUE-17). */
  disruption: ReservationDisruption | null
}

export interface Batch {
  request: BorrowRequest
  lines: BorrowLineView[]
  review_done: number
  review_total: number
  conflict_count: number
  /** P3 right-hand gate panel; computed for pending batches, otherwise all-clear. */
  gate: BatchGate
}

export interface ProjectDetail {
  project: Project
  members: ProjectMemberView[]
  batches: Batch[]
  pending_confirmations: number
  /** 05 A.8 概览列「下一步动作」 */
  next_action: string
}

export interface AssetDetail {
  asset: AssetView
  type: EquipmentType
  reservations: Reservation[]
  handovers: Array<HandoverRecord & { operator_name: string }>
  inspections: Array<
    InspectionRecord & { inspector_name: string; amended_by_name?: string | null; damage: DamageRecord | null }
  >
  loss_closure: LossClosure | null
  evidence: Evidence[]
  audit: AuditEntry[]
  /** Attached accessories of this instance (a3 #19). */
  accessories: AccessoryItem[]
  /** Reservation disruptions linked to this instance (ISSUE-17). */
  disruptions: ReservationDisruption[]
}

export interface Suggestion {
  suggestion_id: string
  type_id: string
  type_name: string
  category_code: CategoryCode
  quantity: number
  reason: string
  /** False when the type is missing from the catalogue (BR-27: never silently substitute). */
  matched: boolean
  compatibility?: CompatibilityStatus
}

export interface SuggestResponse {
  suggestions: Suggestion[]
  degraded: boolean
  degrade_reason?: string | null
  quota_remaining?: number
}

/** Optional client-side override for the AI gateway; sent alongside the description. */
export interface AiRequestSettings {
  api_key?: string
  base_url?: string
  model?: string
}

export interface InboxItem {
  inbox_id: string
  kind: InboxKind
  project_id: string
  project_name: string
  line_id: string | null
  asset_code: string | null
  summary: string
  detail: string
  target_user_id: string
  status: InboxStatus
  created_at: string
}

export interface CheckoutProof {
  /** Legacy single-photo field: still honoured when evidence_ids is absent. */
  evidence_id: string | null
  location_description: string | null
  /** All overall photos of this handover batch; every entry must be uploaded. */
  evidence_ids?: string[]
  /** Per-line difference notes, keyed by line_id, persisted on the handover record. */
  line_notes?: Record<string, string>
}

export interface UploadEvidenceInput {
  purpose: EvidencePurpose
  object_reference?: string
  file?: File
}

export interface CreateProjectInput {
  name: string
  planned_start: string
  planned_end: string
  description: string
  member_ids?: string[]
  equipment_lead_id?: string
}

export interface SubmitSupplementInput {
  project_id: string
  planned_start: string
  planned_end: string
  instance_ids: string[]
  application_note?: string
}

export interface UpdatePendingRequestInput {
  expected_version: number
  planned_start?: string
  planned_end?: string
  instance_ids: string[]
  application_note?: string
}

export interface ResubmitRequestInput {
  expected_version?: number
  planned_start?: string
  planned_end?: string
  instance_ids?: string[]
  application_note?: string
}

export interface AmendInspectionInput {
  expected_version: number
  reason: string
  note?: string
  description?: string
  responsibility_kind?: ResponsibilityKind
  responsible_user_id?: string | null
  supplement_evidence_ids?: string[]
}

export interface ReportInternalDamageInput {
  expected_version?: number
  reason: string
  evidence_ids?: string[]
}

export interface RetireDeviceInput {
  kind: RetireKind
  reason: string
  expected_version?: number
}

export interface AccessoryInput {
  name: string
  unit: string
  expected_qty: number
}

export interface EmergencySwapInput {
  faulty_line_id: string
  spare_instance_id: string
  fault_reason: string
  lead_confirmed: boolean
  receive_proof?: ReceiveInput
  checkout_proof: CheckoutProof
}

export interface EmergencySwapResult {
  swap_id: string
  faulty_line_id: string
  spare_line_id: string
  spare_reservation_id: string
}

export interface AdminOverview {
  pending_approval_projects: number
  pending_approval_requests: number
  checkout_today_projects: number
  checkout_today_lines: number
  awaiting_inspection_projects: number
  awaiting_inspection_lines: number
  overdue_return_projects: number
  overdue_return_lines: number
  open_disruptions: number
  computed_at: string
}

export interface AdminTodoItem {
  project_id: string
  project_code: string
  project_name: string
  lead_name: string
  item_count: number
  request_id?: string
  request_type?: RequestType
  request_version?: number
  earliest_date?: string
}

export interface AdminTodoPage {
  kind: AdminTodoKind
  items: AdminTodoItem[]
  next_cursor: string | null
  computed_at: string
}

export interface DamageInput {
  severity: DamageSeverity
  description: string
  responsibility_kind: ResponsibilityKind
  responsible_user_id: string | null
}

export interface InspectionInput {
  result: InspectionResult
  /** Damage branch; null when the device itself is fine. */
  damage: DamageInput | null
  /** Missing-accessory branch; may co-exist with damage. Empty when nothing is short. */
  missing_items: MissingItem[]
  evidence_ids: string[]
  location_description: string | null
}

/** P7 submit command: writes the project facts, the selected instances and the dates. */
export interface SubmitProjectApplicationInput {
  project_id: string
  /** Existing draft request to submit; omitted means the project's current draft request. */
  request_id?: string
  name: string
  planned_start: string
  planned_end: string
  description: string
  /** Selected instance ids; the draft request's lines are replaced by exactly these. */
  instance_ids: string[]
  /** Optional project participants; the lead is always the project's equipment_lead_id. */
  member_ids?: string[]
  /** Optional free-text summary from the P7 form (subject / scene). */
  application_note?: string
}

/** P9 return receipt: one batch-level overall photo or location for the whole return. */
export interface ReceiveInput {
  evidence_ids?: string[]
  location_description?: string | null
}

/** P10 create-account command. */
export interface CreateAccountInput {
  account: string
  display_name: string
  system_role: SystemRole
  password: string
}

/** P10 edit-account command; `enabled: false` is refused for the signed-in account. */
export interface UpdateAccountInput extends Omit<CreateAccountInput, 'password'> {
  enabled: boolean
  password?: string
}

/** P2 add-device command. */
export interface CreateAssetInput {
  asset_code: string
  type_id: string
  storage_location: string
  condition: string
  serial_number: string
  note: string
  evidence_id: string
}

export interface SubmitProjectApplicationResult {
  project_id: string
  request_id: string
  line_ids: string[]
  version: number
  status: 'pending_approval'
}

export interface ProjectFilter {
  status?: ProjectStatus[]
  /** 'lead' = I am the equipment lead; 'participant' = I am a member; 'all' = every project. */
  role?: 'lead' | 'participant' | 'all'
  include_archived?: boolean
}
