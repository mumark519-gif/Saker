import React, { useEffect, useState } from "react";
import {
  approveTask,
  cancelTask,
  getTask,
  listTasks,
  type AgentTask,
} from "../lib/api";

interface TaskCenterProps {
  onMenuClick: () => void;
}

function formatStatus(status: string): string {
  return status.replace(/_/g, " ");
}

function statusClass(status: string): string {
  return `task-status ${status.replace(/[^a-zA-Z0-9_-]/g, "")}`;
}

function formatDate(value?: string | null): string {
  if (!value) {
    return "";
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString();
}

function isFinished(status: string): boolean {
  return ["completed", "failed", "cancelled"].includes(status);
}

export default function TaskCenter({
  onMenuClick,
}: TaskCenterProps) {
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [selected, setSelected] = useState<AgentTask | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  const load = async () => {
    try {
      setError(null);
      const result = await listTasks();
      setTasks(result);

      if (selected) {
        const updated = result.find(
          (task) => task.id === selected.id
        );

        if (updated) {
          setSelected(updated);
        }
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not load tasks."
      );
    }
  };

  useEffect(() => {
    setLoading(true);

    load().finally(() => {
      setLoading(false);
    });

    const interval = window.setInterval(() => {
      load();
    }, 3000);

    return () => {
      window.clearInterval(interval);
    };
  }, []);

  const openTask = async (id: string) => {
    try {
      setError(null);
      setActionBusy(true);

      const task = await getTask(id);
      setSelected(task);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not load task."
      );
    } finally {
      setActionBusy(false);
    }
  };

  const approve = async () => {
    if (!selected) {
      return;
    }

    try {
      setError(null);
      setActionBusy(true);

      const updated = await approveTask(selected.id);
      setSelected(updated);

      await load();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not approve task."
      );
    } finally {
      setActionBusy(false);
    }
  };

  const cancel = async () => {
    if (!selected) {
      return;
    }

    try {
      setError(null);
      setActionBusy(true);

      const updated = await cancelTask(selected.id);
      setSelected(updated);

      await load();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not cancel task."
      );
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <section className="workspace">
      <header className="top-bar">
        <button
          className="mobile-menu-btn"
          onClick={onMenuClick}
          aria-label="Open sidebar"
        >
          ☰
        </button>

        <div className="top-bar-title">
          <span className="eyebrow">
            Falcon control
          </span>

          <strong>
            Agent tasks
          </strong>
        </div>

        <span className="status-pill">
          {loading ? "Loading" : "Live"}
        </span>
      </header>

      <div className="workspace-header">
        <div>
          <div className="workspace-eyebrow">
            AUTONOMOUS WORK
          </div>

          <h1>
            Tasks
          </h1>

          <p>
            Monitor queued, running,
            awaiting-approval and completed
            agent work.
          </p>
        </div>
      </div>

      {error && (
        <div className="workspace-error">
          {error}
        </div>
      )}

      <div className="workspace-card">
        <div className="section-heading">
          <div>
            <h2>
              Agent activity
            </h2>

            <p className="muted">
              Falcon refreshes task status automatically.
            </p>
          </div>

          <span>
            {tasks.length}
          </span>
        </div>

        <div className="task-list">
          {tasks.length === 0 ? (
            <div className="empty-workspace">
              <div className="workspace-empty-icon">
                F
              </div>

              <h3>
                No tasks yet
              </h3>

              <p className="muted">
                Autonomous tasks will appear here
                when Falcon starts executing work.
              </p>
            </div>
          ) : (
            tasks.map((task) => (
              <button
                className={`task-row ${
                  selected?.id === task.id
                    ? "active"
                    : ""
                }`}
                key={task.id}
                onClick={() => openTask(task.id)}
                disabled={actionBusy}
              >
                <div className="task-row-top">
                  <span
                    className={statusClass(task.status)}
                  >
                    {formatStatus(task.status)}
                  </span>

                  <small>
                    {formatDate(task.created_at)}
                  </small>
                </div>

                <strong>
                  {task.goal}
                </strong>

                {task.project_id && (
                  <span className="task-project">
                    Project: {task.project_id}
                  </span>
                )}
              </button>
            ))
          )}
        </div>
      </div>

      {selected && (
        <div className="workspace-card task-detail">
          <div className="section-heading">
            <div>
              <span className="workspace-eyebrow">
                TASK DETAILS
              </span>

              <h2>
                {selected.goal}
              </h2>
            </div>

            <span
              className={statusClass(
                selected.status
              )}
            >
              {formatStatus(selected.status)}
            </span>
          </div>

          <div className="task-information">
            <div className="task-info-item">
              <span>
                Task ID
              </span>

              <strong>
                {selected.id}
              </strong>
            </div>

            <div className="task-info-item">
              <span>
                Status
              </span>

              <strong>
                {formatStatus(selected.status)}
              </strong>
            </div>

            <div className="task-info-item">
              <span>
                Approval
              </span>

              <strong>
                {selected.approval_required
                  ? selected.approved
                    ? "Approved"
                    : "Required"
                  : "Not required"}
              </strong>
            </div>

            {selected.created_at && (
              <div className="task-info-item">
                <span>
                  Created
                </span>

                <strong>
                  {formatDate(
                    selected.created_at
                  )}
                </strong>
              </div>
            )}

            {selected.started_at && (
              <div className="task-info-item">
                <span>
                  Started
                </span>

                <strong>
                  {formatDate(
                    selected.started_at
                  )}
                </strong>
              </div>
            )}

            {selected.finished_at && (
              <div className="task-info-item">
                <span>
                  Finished
                </span>

                <strong>
                  {formatDate(
                    selected.finished_at
                  )}
                </strong>
              </div>
            )}
          </div>

          {selected.approval_required &&
            !selected.approved &&
            selected.status ===
              "awaiting_approval" && (
              <div className="task-approval">
                <div>
                  <strong>
                    Approval required
                  </strong>

                  <p>
                    This task is waiting for
                    authorization before Falcon
                    continues execution.
                  </p>
                </div>

                <button
                  className="workspace-run"
                  onClick={approve}
                  disabled={actionBusy}
                >
                  {actionBusy
                    ? "Approving..."
                    : "Approve & run"}
                </button>
              </div>
            )}

          <div className="task-output">
            <div className="section-heading">
              <h3>
                Execution output
              </h3>
            </div>

            <pre className="workspace-result">
              {selected.output
                ? JSON.stringify(
                    selected.output,
                    null,
                    2
                  )
                : selected.error
                  ? selected.error
                  : selected.events
                    ? JSON.stringify(
                        selected.events,
                        null,
                        2
                      )
                    : "No output yet."}
            </pre>
          </div>

          {!isFinished(selected.status) && (
            <div className="task-actions">
              <button
                className="danger-outline"
                onClick={cancel}
                disabled={actionBusy}
              >
                {actionBusy
                  ? "Cancelling..."
                  : "Cancel task"}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}