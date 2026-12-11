/**
 * Unified API facade. Screens import from '@/api' only.
 * Routes each module dynamically to real HTTP (`http.ts`) or local demo (`mock.ts`)
 * based on VITE_API_MODE (mock | real | hybrid) and VITE_API_REAL_MODULES.
 */
import { isModuleReal } from './config'
import type { ApiModule } from './config'
import * as http from './http'
import * as mock from './mock'

function route<TArgs extends unknown[], TResult>(
  module: ApiModule,
  httpImpl: (...args: TArgs) => Promise<TResult>,
  mockImpl: (...args: TArgs) => Promise<TResult>,
): (...args: TArgs) => Promise<TResult> {
  return (...args: TArgs) =>
    isModuleReal(module) ? httpImpl(...args) : mockImpl(...args)
}

// Auth & Accounts
export const getCsrf = route('auth', http.getCsrf, mock.getCsrf)
export const login = route('auth', http.login, mock.login)
export const logout = route('auth', http.logout, mock.logout)
export const getMe = route('auth', http.getMe, mock.getMe)
export const listAccounts = route('auth', http.listAccounts, mock.listAccounts)
export const listSystemAccounts = route('auth', http.listSystemAccounts, mock.listSystemAccounts)
export const createAccount = route('auth', http.createAccount, mock.createAccount)
export const updateAccount = route('auth', http.updateAccount, mock.updateAccount)

// Admin Overview & Inbox
export const getAdminOverview = route('admin', http.getAdminOverview, mock.getAdminOverview)
export const listAdminTodos = route('admin', http.listAdminTodos, mock.listAdminTodos)
export const listInbox = route('inbox', http.listInbox, mock.listInbox)

// Projects & Requests
export const listProjects = route('projects', http.listProjects, mock.listProjects)
export const getProject = route('projects', http.getProject, mock.getProject)
export const listBatches = route('projects', http.listBatches, mock.listBatches)
export const createProject = route('projects', http.createProject, mock.createProject)
export const submitProjectApplication = route(
  'projects',
  http.submitProjectApplication,
  mock.submitProjectApplication,
)
export const submitSupplementRequest = route(
  'projects',
  http.submitSupplementRequest,
  mock.submitSupplementRequest,
)
export const updatePendingRequest = route(
  'projects',
  http.updatePendingRequest,
  mock.updatePendingRequest,
)
export const resubmitRequest = route('projects', http.resubmitRequest, mock.resubmitRequest)
export const reopenRequestAsDraft = route(
  'projects',
  http.reopenRequestAsDraft,
  mock.reopenRequestAsDraft,
)
export const cancelLine = route('projects', http.cancelLine, mock.cancelLine)
export const markProjectCompleted = route(
  'projects',
  http.markProjectCompleted,
  mock.markProjectCompleted,
)
export const archiveProject = route('projects', http.archiveProject, mock.archiveProject)

// Review & Confirmations
export const recordReview = route('review', http.recordReview, mock.recordReview)
export const clearReview = route('review', http.clearReview, mock.clearReview)
export const batchReview = route('review', http.batchReview, mock.batchReview)
export const requestChange = route('review', http.requestChange, mock.requestChange)
export const confirmChange = route('review', http.confirmChange, mock.confirmChange)
export const approveBatch = route('review', http.approveBatch, mock.approveBatch)
export const rejectBatch = route('review', http.rejectBatch, mock.rejectBatch)

// Handover & Inspection
export const checkout = route('handover', http.checkout, mock.checkout)
export const emergencySwap = route('handover', http.emergencySwap, mock.emergencySwap)
export const declareReturn = route('handover', http.declareReturn, mock.declareReturn)
export const receive = route('inspect', http.receive, mock.receive)
export const recordReturnEvidence = route(
  'inspect',
  http.recordReturnEvidence,
  mock.recordReturnEvidence,
)
export const inspect = route('inspect', http.inspect, mock.inspect)
export const inspectMany = route('inspect', http.inspectMany, mock.inspectMany)
export const amendInspection = route('inspect', http.amendInspection, mock.amendInspection)
export const closeLoss = route('inspect', http.closeLoss, mock.closeLoss)
export const confirmLoss = route('inspect', http.confirmLoss, mock.confirmLoss)

// Assets, Specs & Disruptions
export const listAssets = route('assets', http.listAssets, mock.listAssets)
export const getAsset = route('assets', http.getAsset, mock.getAsset)
export const createAsset = route('assets', http.createAsset, mock.createAsset)
export const updateAssetBaseline = route(
  'assets',
  http.updateAssetBaseline,
  mock.updateAssetBaseline,
)
export const reportInternalDamage = route(
  'assets',
  http.reportInternalDamage,
  mock.reportInternalDamage,
)
export const completeRepair = route('assets', http.completeRepair, mock.completeRepair)
export const retireDevice = route('assets', http.retireDevice, mock.retireDevice)
export const upsertAccessory = route('assets', http.upsertAccessory, mock.upsertAccessory)
export const deleteAccessory = route('assets', http.deleteAccessory, mock.deleteAccessory)
export const listEquipmentTypes = route(
  'assets',
  http.listEquipmentTypes,
  mock.listEquipmentTypes,
)
export const updateEquipmentTypeSpecs = route(
  'assets',
  http.updateEquipmentTypeSpecs,
  mock.updateEquipmentTypeSpecs,
)
export const checkCompatibility = route(
  'assets',
  http.checkCompatibility,
  mock.checkCompatibility,
)
export const listDisruptions = route('assets', http.listDisruptions, mock.listDisruptions)
export const reviewDisruptionRecovery = route(
  'assets',
  http.reviewDisruptionRecovery,
  mock.reviewDisruptionRecovery,
)

// Files & AI
export const uploadEvidence = route('files', http.uploadEvidence, mock.uploadEvidence)
export const suggest = route('ai', http.suggest, mock.suggest)

export { ApiError, isApiError, toApiError } from './errors'
export { registerUnauthorizedHandler } from './http'
export { getApiBaseUrl, getApiMode, isDemoToolsEnabled, isModuleReal } from './config'
