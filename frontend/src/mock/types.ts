import type {
  AccessoryItem,
  AuditEntry,
  BorrowLine,
  BorrowRequest,
  DamageRecord,
  EmergencySwapRecord,
  EquipmentInstance,
  EquipmentType,
  Evidence,
  HandoverRecord,
  InboxItem,
  InspectionRecord,
  LeadConfirmation,
  LossClosure,
  Project,
  ProjectMember,
  Reservation,
  ReservationDisruption,
  ReturnDeclaration,
  User,
} from '../types/entities'

export interface SeedMeta {
  label: string
  demo_today: string
  timezone: string
  revision: number
}

/** Shape of mock/seed.json — the single data source for the whole demo. */
export interface SeedData {
  meta: SeedMeta
  users: User[]
  projects: Project[]
  project_members: ProjectMember[]
  equipment_types: EquipmentType[]
  equipment_instances: EquipmentInstance[]
  borrow_requests: BorrowRequest[]
  borrow_lines: BorrowLine[]
  return_declarations: ReturnDeclaration[]
  accessory_items: AccessoryItem[]
  lead_confirmations: LeadConfirmation[]
  reservations: Reservation[]
  handover_records: HandoverRecord[]
  inspection_records: InspectionRecord[]
  damage_records: DamageRecord[]
  loss_closures: LossClosure[]
  evidence: Evidence[]
  audit_entries: AuditEntry[]
  inbox_items: InboxItem[]
  reservation_disruptions?: ReservationDisruption[]
  emergency_swaps?: EmergencySwapRecord[]
}
