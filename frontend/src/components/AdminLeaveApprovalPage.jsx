import { useEffect, useState } from "react";
import { getAllLeaves, reviewLeaveRequest } from "../api";

const FILTER_OPTIONS = ["PENDING", "APPROVED", "REJECTED", "ALL"];

const LEAVE_TYPE_LABELS = {
  FULL_DAY: "Full Day",
  HALF_DAY_MORNING: "Half Day (Morning)",
  HALF_DAY_AFTERNOON: "Half Day (Afternoon)",
  PLANNED: "Full Day",
};

function getStatusBadgeClass(status) {
  if (status === "APPROVED") return "badge-approved";
  if (status === "REJECTED") return "badge-rejected";
  return "badge-pending";
}

export default function AdminLeaveApprovalPage() {
  const [statusFilter, setStatusFilter] = useState("PENDING");
  const [leaves, setLeaves] = useState([]);
  const [remarksById, setRemarksById] = useState({});
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionMessage, setActionMessage] = useState("");
  const [processingId, setProcessingId] = useState(null);

  async function loadLeaves(filterValue) {
    setIsLoading(true);
    setError("");
    try {
      const data = await getAllLeaves(filterValue);
      setLeaves(data);
    } catch (err) {
      setError(err.message || "Failed to load leave requests.");
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    loadLeaves(statusFilter);
  }, [statusFilter]);

  async function handleReview(leaveId, decision) {
    setError("");
    setActionMessage("");
    setProcessingId(leaveId);

    try {
      const remark = (remarksById[leaveId] || "").trim();
      await reviewLeaveRequest(leaveId, decision, remark);
      setActionMessage(`Leave request #${leaveId} marked as ${decision}.`);
      await loadLeaves(statusFilter);
    } catch (err) {
      setError(err.message || "Could not update leave request.");
    } finally {
      setProcessingId(null);
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h1 className="card-title">Leave Approvals</h1>
          <p className="card-subtitle">
            Review teacher leave requests and record approval or rejection
            remarks.
          </p>
        </div>

        <div className="filter-tabs" role="tablist" aria-label="Filter leaves">
          {FILTER_OPTIONS.map((option) => (
            <button
              key={option}
              type="button"
              role="tab"
              aria-selected={statusFilter === option}
              className={`nav-tab ${statusFilter === option ? "active" : ""}`}
              onClick={() => {
                setActionMessage("");
                setStatusFilter(option);
              }}
            >
              {option}
            </button>
          ))}
        </div>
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
        <p className="muted-text">Loading leave requests...</p>
      ) : leaves.length === 0 ? (
        <div className="empty-state">
          No leave requests found for filter: <strong>{statusFilter}</strong>.
        </div>
      ) : (
        <div className="leave-card-list">
          {leaves.map((item) => {
            const isPending =
              item.status === "PENDING" || item.status === "PENDING_APPROVAL";
            const isBusy = processingId === item.id;

            return (
              <article key={item.id} className="leave-card">
                <div className="leave-card-top">
                  <div>
                    <strong>{item.teacher_name}</strong>{" "}
                    <span className="muted-text">({item.teacher_email})</span>
                    <div className="muted-text" style={{ marginTop: "0.2rem" }}>
                      Date: <strong>{item.leave_date}</strong> · Type:{" "}
                      <strong>
                        {LEAVE_TYPE_LABELS[item.leave_type] || item.leave_type}
                      </strong>
                    </div>
                  </div>
                  <span className={`badge ${getStatusBadgeClass(item.status)}`}>
                    {item.status}
                  </span>
                </div>

                <div>
                  <span className="muted-text">Reason: </span>
                  <span>{item.reason || "No reason provided"}</span>
                </div>

                {isPending ? (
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
                        onClick={() => handleReview(item.id, "APPROVED")}
                      >
                        {isBusy ? "Saving..." : "Approve"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger"
                        disabled={isBusy}
                        onClick={() => handleReview(item.id, "REJECTED")}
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
          })}
        </div>
      )}
    </section>
  );
}
