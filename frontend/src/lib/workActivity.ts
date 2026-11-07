const labels: Record<string, string> = {
  JOB_CREATED: "Task created",
  JOB_QUEUED: "Waiting for a worker",
  PLANNING_STARTED: "Planning the work",
  PERMISSION_CHECKED: "Checking access",
  BUDGET_CHECKED: "Checking limits",
  ACTION_STARTED: "Working on a step",
  ACTION_COMMITTED: "Step recorded",
  ACTION_RECONCILED: "Recovered previous work",
  FILE_CHANGED: "Source files updated",
  TESTS_EXECUTED: "Test suite executed",
  VERIFICATION_PASSED: "Verification passed",
  VERIFICATION_FAILED: "Verification failed",
  REPAIR_STARTED: "Repairing the result",
  BUDGET_WARNING: "Approaching a limit",
  JOB_RESUMED: "Task resumed",
  JOB_COMPLETED: "Task completed",
  JOB_FAILED: "Task failed",
  JOB_PAUSED: "Task paused",
  JOB_PAUSE_REQUESTED: "Pause requested",
  STEP_RETURNED_AFTER_STOP: "Response received after cancellation",
  STEP_RETURNED_AFTER_LEASE_LOSS: "Response received from a superseded worker",
  PHASE_CHANGED: "Moving to the next step",
};

export function workActivityLabel(type: string): string {
  return labels[type] || type.toLowerCase().replace(/_/g, " ").replace(/^./, letter => letter.toUpperCase());
}
