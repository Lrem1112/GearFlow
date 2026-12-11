import type {
  AuditAction,
  CategoryCode,
  CompatibilityStatus,
  DamageSeverity,
  DisruptionStatus,
  HandoverKind,
  InboxKind,
  InspectionResult,
  LeadConfirmationState,
  LineStatus,
  PhysicalStatus,
  ProjectStatus,
  RequestStatus,
  RequestType,
  ReservationStatus,
  RetireKind,
  ReviewResult,
  SystemRole,
} from './entities'

export type Tone = 'success' | 'info' | 'warning' | 'danger' | 'neutral'

export const SYSTEM_ROLE_LABELS: Record<SystemRole, string> = {
  system_admin: '系统管理员',
  equipment_manager: '设备库管理员',
  member: '普通成员',
}

export const PROJECT_STATUS_LABELS: Record<ProjectStatus, string> = {
  draft: '草稿',
  pending_approval: '待审批',
  rejected: '已驳回',
  active: '活跃',
  completed: '已完成',
  archived: '已归档',
}

export const PROJECT_STATUS_TONE: Record<ProjectStatus, Tone> = {
  draft: 'neutral',
  pending_approval: 'warning',
  rejected: 'danger',
  active: 'info',
  completed: 'success',
  archived: 'neutral',
}

export const REQUEST_TYPE_LABELS: Record<RequestType, string> = {
  initial: '初始',
  supplement: '追加',
}

export const REQUEST_STATUS_LABELS: Record<RequestStatus, string> = {
  draft: '草稿',
  pending_approval: '待审批',
  approved: '已批准',
  rejected: '已驳回',
  cancelled: '已取消',
  in_progress: '执行中',
  completed: '已完成',
}

export const REQUEST_STATUS_TONE: Record<RequestStatus, Tone> = {
  draft: 'neutral',
  pending_approval: 'warning',
  approved: 'success',
  rejected: 'danger',
  cancelled: 'neutral',
  in_progress: 'info',
  completed: 'neutral',
}

export const LINE_STATUS_LABELS: Record<LineStatus, string> = {
  pending_review: '待核查',
  awaiting_confirmation: '待负责人确认',
  ready_for_checkout: '待出库',
  checked_out: '已出库',
  awaiting_inspection: '待验收',
  inspected: '已验收',
  rejected: '已驳回',
  cancelled: '已取消',
  closed_lost: '已关闭（遗失）',
}

export const LINE_STATUS_TONE: Record<LineStatus, Tone> = {
  pending_review: 'warning',
  awaiting_confirmation: 'warning',
  ready_for_checkout: 'success',
  checked_out: 'info',
  awaiting_inspection: 'warning',
  inspected: 'success',
  rejected: 'danger',
  cancelled: 'neutral',
  closed_lost: 'neutral',
}

export const PHYSICAL_STATUS_LABELS: Record<PhysicalStatus, string> = {
  available: '可使用',
  in_use: '使用中',
  awaiting_inspection: '待验收',
  under_repair: '待维修',
  retired: '已弃用',
}

export const PHYSICAL_STATUS_TONE: Record<PhysicalStatus, Tone> = {
  available: 'success',
  in_use: 'info',
  awaiting_inspection: 'warning',
  under_repair: 'danger',
  retired: 'neutral',
}

export const RESERVATION_STATUS_LABELS: Record<ReservationStatus, string> = {
  valid: '有效',
  checked_out: '已出库',
  released: '已释放',
}

export const RESERVATION_STATUS_TONE: Record<ReservationStatus, Tone> = {
  valid: 'success',
  checked_out: 'info',
  released: 'neutral',
}

export const REVIEW_RESULT_LABELS: Record<ReviewResult, string> = {
  unreviewed: '未核查',
  passed: '核查通过',
}

export const REVIEW_RESULT_TONE: Record<ReviewResult, Tone> = {
  unreviewed: 'warning',
  passed: 'success',
}

export const LEAD_CONFIRMATION_LABELS: Record<LeadConfirmationState, string> = {
  not_applicable: '不适用',
  pending: '待负责人确认',
  accepted: '已接受',
  rejected: '已拒绝',
}

export const LEAD_CONFIRMATION_TONE: Record<LeadConfirmationState, Tone> = {
  not_applicable: 'neutral',
  pending: 'warning',
  accepted: 'success',
  rejected: 'danger',
}

export const CATEGORY_LABELS: Record<CategoryCode, string> = {
  CAM: '摄像机',
  LEN: '镜头',
  LGT: '灯光',
  AUD: '音频',
  SUP: '支撑',
  BAT: '电池',
  DAT: '存储',
}

export const HANDOVER_KIND_LABELS: Record<HandoverKind, string> = {
  checkout: '出库',
  receive: '接收',
}

export const INSPECTION_RESULT_LABELS: Record<InspectionResult, string> = {
  intact: '完好',
  abnormal: '异常',
}

export const INSPECTION_RESULT_TONE: Record<InspectionResult, Tone> = {
  intact: 'success',
  abnormal: 'danger',
}

export const DAMAGE_SEVERITY_LABELS: Record<DamageSeverity, string> = {
  minor: '轻微',
  moderate: '中等',
  severe: '严重',
}

export const DAMAGE_SEVERITY_TONE: Record<DamageSeverity, Tone> = {
  minor: 'warning',
  moderate: 'warning',
  severe: 'danger',
}

export const INBOX_KIND_LABELS: Record<InboxKind, string> = {
  change_confirmation: '调配确认',
  loss_confirmation: '遗失确认',
  reservation_disrupted: '预约受阻',
}

export const INBOX_KIND_TONE: Record<InboxKind, Tone> = {
  change_confirmation: 'warning',
  loss_confirmation: 'danger',
  reservation_disrupted: 'danger',
}

export const DISRUPTION_STATUS_LABELS: Record<DisruptionStatus, string> = {
  open: '受阻待协调',
  recovered: '已复核放行',
  cancelled: '已取消闭环',
}

export const DISRUPTION_STATUS_TONE: Record<DisruptionStatus, Tone> = {
  open: 'danger',
  recovered: 'success',
  cancelled: 'neutral',
}

export const COMPATIBILITY_STATUS_LABELS: Record<CompatibilityStatus, string> = {
  match: '兼容匹配',
  mismatch: '规格不兼容',
  unknown: '待人工核实',
}

export const COMPATIBILITY_STATUS_TONE: Record<CompatibilityStatus, Tone> = {
  match: 'success',
  mismatch: 'danger',
  unknown: 'warning',
}

export const RETIRE_KIND_LABELS: Record<RetireKind, string> = {
  damage_scrap: '损坏报废',
  obsolete: '非损坏性淘汰',
}

export const AUDIT_ACTION_LABELS: Record<AuditAction, string> = {
  create_project: '新建项目',
  submit: '提交申请',
  submit_supplement: '提交追加申请',
  update_pending_request: '修改待审清单',
  resubmit: '重开原单',
  record_review: '核查通过',
  batch_review: '批量核查',
  propose_change: '提出调配',
  confirm_change: '负责人确认',
  approve: '批准本批',
  reject: '驳回本批',
  cancel_line: '取消预约',
  checkout: '确认出库',
  emergency_swap: '应急换机',
  receive: '确认收到',
  declare_return: '申请归还',
  initiate_early_return: '申请提前归还',
  accept_early_return: '受理提前归还',
  inspect: '提交验收',
  amend_inspection: '修订验收资料',
  close_loss: '遗失关闭',
  mark_completed: '标记拍摄完毕',
  archive: '项目归档',
  create_asset: '添加设备',
  update_baseline: '更新外观基准图',
  report_internal_damage: '库内损坏登记',
  mark_affected: '标记预约受阻',
  review_recovery: '复核恢复预约',
  upsert_accessory: '维护随附配件',
  delete_accessory: '删除随附配件',
  update_type_specs: '维护型号规格',
  create_account: '创建账号',
  update_account: '更新账号',
  reopen_draft: '转草稿修改',
  complete_repair: '维修回库',
  retire_device: '设备弃用',
}
