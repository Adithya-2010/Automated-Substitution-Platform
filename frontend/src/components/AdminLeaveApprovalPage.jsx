import { useEffect, useState } from "react";
import {
  acknowledgeUnplannedLeave,
  closeClassRequest,
  getAllClassRequests,
  getAllLeaves,
  reviewLeaveRequest,
} from "../api";
import { formatLeavePeriodRange } from "../constants/schedule";

const LEAVE_FILTERS = ["PENDING", "AUTO_ACTIVE", "APPROVED", "REJECTED", "ALL"];
const CLASS_REQUEST_FILTERS = ["OPEN", "CLOSED", "ALL"];

function getLeaveStatusBadgeClass(status) {
  if (status === "APPROVED") return "badge-approved";
  if (status === "AUTO_ACTIVE") return "badge-instructional";
  if (status === "REJECTED" || status === "SUPERSEDED") return "badge-rejected";
  return "badge-pending";
}

function getLeaveFilterLabel(option) {
  return option === "AUTO_ACTIVE" ? "UNPLANNED" : option;
}

function getClassStatusBadgeClass(status) {
  return status === "OPEN" ? "badge-approved" : "badge-non-instructional";
}

function formatIsoDate(isoString) {
  if (!isoString) return "—";
  return isoString.slice(0, 10);
}

export default function AdminLeaveApprovalPage() {
  const [activeQueue, setActiveQueue] = useState("leaves");
  const [leaveFilter, setLeaveFilter] = useState("PENDING");
  const [classFilter, setClassFilter] = useState("OPEN");
  const [items, setItems] = useState([]);
  const [remarksById, setRemarksById] = useState({});
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionMessage, setActionMessage] = useState("");
  const [processingId, setProcessingId] = useState(null);

  const currentFilter = activeQueue === "leaves" ? leaveFilter : classFilter;
  const filterOptions =
    activeQueue === "leaves" ? LEAVE_FILTERS : CLASS_REQUEST_FILTERS;

  async function loadQueue(queue, filterValue) {
    setIsLoading(true);
    setError("");
    try {
      const data =
        queue === "leaves"
          ? await getAllLeaves(filterValue)
          : await getAllClassRequests(filterValue);
      setItems(data);
    } catch (err) {
      setError(err.message || "Failed to load requests.");
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    loadQueue(activeQueue, currentFilter);
  }, [activeQueue, currentFilter]);

  async function handleReviewLeave(leaveId, decision) {
    setError("");
    setActionMessage("");
    setProcessingId(leaveId);

    try {
      const remark = (remarksById[leaveId] || "").trim();
      await reviewLeaveRequest(leaveId, decision, remark);
      setActionMessage(`Leave request #${leaveId} marked as ${decision}.`);
      await loadQueue(activeQueue, currentFilter);
    } catch (err) {
      setError(err.message || "Could not update leave request.");
    } finally {
      setProcessingId(null);
    }
  }

  async function handleCloseClassRequest(requestId) {
    setError("");
    setActionMessage("");
    setProcessingId(requestId);

    try {
      await closeClassRequest(requestId);
      setActionMessage(`Class request #${requestId} closed.`);
      await loadQueue(activeQueue, currentFilter);
    } catch (err) {
      setError(err.message || "Could not close class request.");
    } finally {
      setProcessingId(null);
    }
  }

  async function handleAuditAck(leaveId) {
    setError("");
    setActionMessage("");
    setProcessingId(leaveId);

    try {
      const updated = await acknowledgeUnplannedLeave(leaveId);
      setActionMessage(
        updated.admin_acknowledged === 1
          ? `Unplanned leave #${leaveId} marked as Audit Acknowledged.`
          : `Audit acknowledgement cleared for leave #${leaveId}.`
      );
      await loadQueue(activeQueue, currentFilter);
    } catch (err) {
      setError(err.message || "Could not update audit acknowledgement.");
    } finally {
      setProcessingId(null);
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h1 className="card-title">
            {activeQueue === "leaves"
              ? "Leave Approvals"
              : "Open Class Requests"}
          </h1>
          <p className="card-subtitle">
            {activeQueue === "leaves"
              ? "Review teacher leave requests and record approval or rejection remarks."
              : "View and manage standing extra-class requests across all teachers."}
          </p>
        </div>

        <div className="filter-tabs" role="tablist" aria-label="Request queue">
          <button
            type="button"
            role="tab"
            aria-selected={activeQueue === "leaves"}
            className={`nav-tab ${activeQueue === "leaves" ? "active" : ""}`}
            onClick={() => {
              setActionMessage("");
              setActiveQueue("leaves");
            }}
          >
            Leave Requests
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeQueue === "class-requests"}
            className={`nav-tab ${
              activeQueue === "class-requests" ? "active" : ""
            }`}
            onClick={() => {
              setActionMessage("");
              setActiveQueue("class-requests");
            }}
          >
            Class Requests
          </button>
        </div>
      </div>

      <div
        className="filter-tabs"
        role="tablist"
        aria-label="Filter status"
        style={{ marginBottom: "1rem" }}
      >
        {filterOptions.map((option) => (
          <button
            key={option}
            type="button"
            role="tab"
            aria-selected={currentFilter === option}
            className={`nav-tab ${currentFilter === option ? "active" : ""}`}
            onClick={() => {
              setActionMessage("");
              if (activeQueue === "leaves") {
                setLeaveFilter(option);
              } else {
                setClassFilter(option);
              }
            }}
          >
            {getLeaveFilterLabel(option)}
          </button>
        ))}
      </div>

      {error && (
        <div className="alert-error" role="alert" style={{ marginBottom: "1rem" }}>
          {error}
        </div>
      )}

      {actionMessage && (
        <div
          className="alert-success"
          role="status"
          style={{ marginBottom: "1rem" }}
        >
          {actionMessage}
        </div>
      )}

      {isLoading ? (
        <p className="muted-text">Loading requests...</p>
      ) : items.length === 0 ? (
        <div className="empty-state">
          No {activeQueue === "leaves" ? "leave" : "class"} requests found for
          filter: <strong>{getLeaveFilterLabel(currentFilter)}</strong>.
        </div>
      ) : (
        <div className="leave-card-list">
          {items.map((item) => {
            const isBusy = processingId === item.id;

            if (activeQueue === "leaves") {
              const isPending =
                item.status === "PENDING" || item.status === "PENDING_APPROVAL";
              const isUnplanned =
                item.is_unplanned === 1 || item.status === "AUTO_ACTIVE";
              const isAuditAcked = item.admin_acknowledged === 1;

              return (
                <article key={`leave-${item.id}`} className="leave-card">
                  <div className="leave-card-top">
                    <div>
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: "0.45rem",
                          flexWrap: "wrap",
                        }}
                      >
                        <strong>{item.teacher_name}</strong>
                        <span className="muted-text">
                          ({item.teacher_email})
                        </span>
                        {isUnplanned && (
                          <span className="badge badge-rejected">
                            UNPLANNED
                          </span>
                        )}
                      </div>
                      <div
                        className="muted-text"
                        style={{ marginTop: "0.2rem" }}
                      >
                        Date: <strong>{item.leave_date}</strong> · Coverage:{" "}
                        <strong>
                          {formatLeavePeriodRange(
                            item.leave_type,
                            item.start_period,
                            item.end_period
                          )}
                        </strong>
                      </div>
                    </div>
                    <span
                      className={`badge ${getLeaveStatusBadgeClass(
                        item.status
                      )}`}
                    >
                      {item.status === "AUTO_ACTIVE"
                        ? "UNPLANNED"
                        : item.status}
                    </span>
                  </div>

                  <div>
                    <span className="muted-text">Reason: </span>
                    <span>{item.reason || "No reason provided"}</span>
                  </div>

                  {item.proposed_subs && item.proposed_subs.length > 0 && (
                    <div
                      style={{
                        marginTop: "0.5rem",
                        padding: "0.65rem 0.8rem",
                        borderRadius: "8px",
                        backgroundColor: "var(--bg-subtle)",
                        border: "1px solid var(--border-color)",
                      }}
                    >
                      <div
                        style={{
                          fontSize: "0.82rem",
                          fontWeight: 700,
                          marginBottom: "0.4rem",
                        }}
                      >
                        Teacher-Proposed Substitutes (overrides engine if free)
                      </div>
                      <div
                        style={{
                          display: "flex",
                          flexDirection: "column",
                          gap: "0.35rem",
                          fontSize: "0.84rem",
                        }}
                      >
                        {item.proposed_subs.map((ps) => (
                          <div
                            key={`${item.id}-ps-${ps.period_number}`}
                            style={{
                              display: "flex",
                              alignItems: "center",
                              gap: "0.5rem",
                              flexWrap: "wrap",
                            }}
                          >
                            <span>
                              <strong>P{ps.period_number}</strong> ({ps.grade} -{" "}
                              {ps.section}):{" "}
                              <strong>{ps.recommended_teacher_name}</strong>
                            </span>
                            {!ps.available ? (
                              <span className="badge badge-rejected">
                                Conflict: {ps.warnings.join(", ")} (will fallback)
                              </span>
                            ) : ps.warnings.length > 0 ? (
                              <span className="badge badge-pending">
                                ⚠ {ps.warnings.join(", ")}
                              </span>
                            ) : (
                              <span className="badge badge-approved">
                                Clear
                              </span>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {isUnplanned ? (
                    <div className="button-row">
                      <button
                        type="button"
                        className={`btn ${
                          isAuditAcked ? "btn-success" : "btn-secondary"
                        }`}
                        disabled={isBusy}
                        onClick={() => handleAuditAck(item.id)}
                      >
                        {isBusy
                          ? "Saving..."
                          : isAuditAcked
                            ? "Acknowledged ✓"
                            : "Audit Ack"}
                      </button>
                    </div>
                  ) : isPending ? (
                    <div className="leave-card-actions">
                      <div className="form-field">
                        <label
                          className="form-label"
                          htmlFor={`remark-${item.id}`}
                        >
                          Admin Remarks (Optional)
                        </label>
                        <input
                          id={`remark-${item.id}`}
                          type="text"
                          className="form-input"
                          value={remarksById[item.id] || ""}
                          onChange={(e) =>
                            setRemarksById((prev) => ({
                              ...prev,
                              [item.id]: e.target.value,
                            }))
                          }
                          placeholder="Optional note for the teacher..."
                          disabled={isBusy}
                        />
                      </div>

                      <div className="button-row">
                        <button
                          type="button"
                          className="btn btn-success"
                          disabled={isBusy}
                          onClick={() => handleReviewLeave(item.id, "APPROVED")}
                        >
                          {isBusy ? "Saving..." : "Approve"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger"
                          disabled={isBusy}
                          onClick={() => handleReviewLeave(item.id, "REJECTED")}
                        >
                          {isBusy ? "Saving..." : "Reject"}
                        </button>
                      </div>
                    </div>
                  ) : (
                    item.admin_remarks && (
                      <div>
                        <span className="muted-text">Admin Remarks: </span>
                        <span>{item.admin_remarks}</span>
                      </div>
                    )
                  )}
                </article>
              );
            }

            return (
              <article key={`class-${item.id}`} className="leave-card">
                <div className="leave-card-top">
                  <div>
                    <strong>{item.teacher_name}</strong>{" "}
                    <span className="muted-text">({item.teacher_email})</span>
                    <div className="muted-text" style={{ marginTop: "0.2rem" }}>
                      Class:{" "}
                      <strong>
                        {item.grade} - {item.section}
                      </strong>{" "}
                      · Subject: <strong>{item.subject}</strong> · Opened:{" "}
                      <strong>{formatIsoDate(item.created_at)}</strong>
                    </div>
                  </div>
                  <span
                    className={`badge ${getClassStatusBadgeClass(item.status)}`}
                  >
                    {item.status}
                  </span>
                </div>

                <div>
                  <span className="muted-text">Reason: </span>
                  <span>{item.reason || "No reason provided"}</span>
                </div>

                {item.status === "OPEN" ? (
                  <div>
                    <button
                      type="button"
                      className="btn btn-danger-outline"
                      disabled={isBusy}
                      onClick={() => handleCloseClassRequest(item.id)}
                    >
                      {isBusy ? "Closing..." : "Close"}
                    </button>
                  </div>
                ) : (
                  <div className="muted-text">
                    Closed on {formatIsoDate(item.closed_at)}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
