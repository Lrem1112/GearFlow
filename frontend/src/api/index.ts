/**
 * Production-shaped API surface. Screens import from '@/api' only; the demo
 * implementation lives in mock.ts and mutates the Pinia data store.
 *
 * Contract note: every function returns a Promise and fails with ApiError.
 * confirmChange(confirmationId) accepts the line id used by P8's ?confirm=<lineId>.
 */
export {
  approveBatch,
  archiveProject,
  batchReview,
  cancelLine,
  checkout,
  closeLoss,
  completeRepair,
  confirmLoss,
  clearReview,
  createAccount,
  createAsset,
  confirmChange,
  declareReturn,
  getAsset,
  getProject,
  inspect,
  inspectMany,
  listAccounts,
  listAssets,
  listBatches,
  listInbox,
  listProjects,
  listSystemAccounts,
  login,
  logout,
  markProjectCompleted,
  receive,
  recordReturnEvidence,
  recordReview,
  reopenRequestAsDraft,
  rejectBatch,
  requestChange,
  retireDevice,
  resubmitRequest,
  submitProjectApplication,
  suggest,
  updateAccount,
  uploadEvidence,
} from './mock'

export { ApiError, isApiError, toApiError } from './errors'
