import { useEffect, useState } from "react";
import { createLeaveRequest, createUnplannedLeave, getMyLeaves } from "../api";
import {
  formatLeavePeriodRange,
  PERIOD_SCHEDULE,
} from "../constants/schedule";

function getStatusBadgeClass(status) {
  if (status === "APPROVED") return "badge-approved";
  if (status === "AUTO_ACTIVE") return "badge-instructional";
  if (status === "REJECTED" || status === "SUPERSEDED") return "badge-rejected";
  return "badge-pending";
}

function getStatusLabel(item) {
  if (item.status === "AUTO_ACTIVE" || item.is_unplanned === 1) {
    return "UNPLANNED";
  }
  return item.status;
}

export default function TeacherLeavePage() {
  const [mode, setMode] = useState("planned"); // "planned" | "unplanned"
  const [leaveDate, setLeaveDate] = useState("");
  const [leaveType, setLeaveType] = useState("FULL_DAY");
  const [startPeriod, setStartPeriod] = useState(1);
  const [endPeriod, setEndPeriod] = useState(11);
  const [reason, setReason] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [submitSuccess, setSubmitSuccess] = useState("");

  const [leaves, setLeaves] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  async function loadMyLeaves() {
    setIsLoading(true);
    setLoadError("");
    try {
      const data = await getMyLeaves();
      setLeaves(data);
    } catch (err) {
      setLoadError(err.message || "Failed to load your leave requests.");
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    loadMyLeaves();
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitError("");
    setSubmitSuccess("");
    setIsSubmitting(true);

    try {
      const sp = leaveType === "PERIOD_RANGE" ? startPeriod : 1;
      const ep = leaveType === "PERIOD_RANGE" ? endPeriod : 11;
      if (mode === "planned") {
        await createLeaveRequest(leaveDate, leaveType, reason.trim(), sp, ep);
        setSubmitSuccess(`Planned leave request submitted for ${leaveDate}.`);
      } else {
        const res = await createUnplannedLeave(
          leaveDate,
          leaveType,
          reason.trim(),
          sp,
          ep
        );
        setSubmitSuccess(
          `Urgent unplanned leave notice activated for ${leaveDate} (${res.generated_count ?? 0} substitution slot(s) queued for Admin).`
        );
      }
      setLeaveDate("");
      setLeaveType("FULL_DAY");
      setStartPeriod(1);
      setEndPeriod(11);
      setReason("");
      await loadMyLeaves();
    } catch (err) {
      setSubmitError(err.message || "Could not submit leave request.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="page-stack">
      <section className="card" data-demo="teacher-leave-form">
        <div className="card-header">
          <div>
            <h1 className="card-title">
              {mode === "planned"
                ? "Request Planned Leave"
                : "Unplanned / Emergency Leave Notice"}
            </h1>
            <p className="card-subtitle">
              {mode === "planned"
                ? "Submit a planned leave request for administrator approval. Weekends and declared holidays are blocked."
                : "Report an urgent absence. Unplanned leaves activate immediately without waiting for approval."}
            </p>
          </div>

          <div className="filter-tabs" role="tablist" aria-label="Leave mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "planned"}
              className={`nav-tab ${mode === "planned" ? "active" : ""}`}
              onClick={() => {
                setMode("planned");
                setSubmitError("");
                setSubmitSuccess("");
              }}
            >
              Planned Leave Request
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "unplanned"}
              className={`nav-tab ${mode === "unplanned" ? "active" : ""}`}
              onClick={() => {
                setMode("unplanned");
                setSubmitError("");
                setSubmitSuccess("");
              }}
            >
              Unplanned / Emergency Leave Notice
            </button>
          </div>
        </div>

        {mode === "unplanned" && (
          <div
            className="alert-warning"
            role="note"
            style={{ marginBottom: "1rem" }}
          >
            <strong>Immediate Activation:</strong> Unplanned Leave Notices
            bypass approval, enter <strong>AUTO-ACTIVE</strong> immediately,
            generate draft substitutions, and alert all Administrators for
            post-facto audit acknowledgement.
          </div>
        )}

        <form className="form-stack" onSubmit={handleSubmit}>
          {submitError && (
            <div className="alert-error" role="alert">
              {submitError}
            </div>
          )}
          {submitSuccess && (
            <div className="alert-success" role="status">
              {submitSuccess}
            </div>
          )}

          <div className="inline-form-row">
            <div className="form-field">
              <label className="form-label" htmlFor="leave-date-input">
                Leave Date
              </label>
              <input
                id="leave-date-input"
                type="date"
                className="form-input"
                value={leaveDate}
                onChange={(e) => setLeaveDate(e.target.value)}
                required
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="leave-type-select">
                Leave Type
              </label>
              <select
                id="leave-type-select"
                className="form-input"
                value={leaveType}
                onChange={(e) => {
                  const nextType = e.target.value;
                  setLeaveType(nextType);
                  if (nextType === "PERIOD_RANGE") {
                    setStartPeriod(1);
                    setEndPeriod(4);
                  } else {
                    setStartPeriod(1);
                    setEndPeriod(11);
                  }
                }}
              >
                <option value="FULL_DAY">
                  Full Day (All Periods: P1 – P11)
                </option>
                <option value="PERIOD_RANGE">
                  Custom Period Range (Select Start &amp; End Period)
                </option>
              </select>
            </div>
          </div>

          {leaveType === "PERIOD_RANGE" && (
            <div className="inline-form-row">
              <div className="form-field">
                <label className="form-label" htmlFor="leave-start-period">
                  From Period
                </label>
                <select
                  id="leave-start-period"
                  className="form-input"
                  value={startPeriod}
                  onChange={(e) => {
                    const nextStart = Number(e.target.value);
                    setStartPeriod(nextStart);
                    if (endPeriod < nextStart) {
                      setEndPeriod(nextStart);
                    }
                  }}
                >
                  {PERIOD_SCHEDULE.map((p) => (
                    <option key={p.periodNumber} value={p.periodNumber}>
                      {p.label} ({p.time}){p.isCep ? " [CEP]" : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="leave-end-period">
                  To Period
                </label>
                <select
                  id="leave-end-period"
                  className="form-input"
                  value={endPeriod}
                  onChange={(e) => setEndPeriod(Number(e.target.value))}
                >
                  {PERIOD_SCHEDULE.map((p) => (
                    <option
                      key={p.periodNumber}
                      value={p.periodNumber}
                      disabled={p.periodNumber < startPeriod}
                    >
                      {p.label} ({p.time}){p.isCep ? " [CEP]" : ""}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}

          <div className="form-field">
            <label className="form-label" htmlFor="leave-reason-input">
              Reason (Optional)
            </label>
            <textarea
              id="leave-reason-input"
              className="form-input"
              rows={3}
              maxLength={300}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={
                mode === "planned"
                  ? "Briefly describe the reason for your planned leave..."
                  : "Optional note (e.g., sudden illness, family emergency)..."
              }
            />
          </div>

          <div>
            <button
              type="submit"
              className={`btn ${
                mode === "unplanned" ? "btn-danger" : "btn-primary"
              }`}
              disabled={isSubmitting}
            >
              {isSubmitting
                ? "Submitting..."
                : mode === "planned"
                  ? "Submit Leave Request"
                  : "Submit Urgent Unplanned Leave"}
            </button>
          </div>
        </form>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">My Leave History</h2>
            <p className="card-subtitle">
              Track planned approvals, auto-active unplanned notices, and
              administrator remarks.
            </p>
          </div>
        </div>

        {loadError && (
          <div className="alert-error" role="alert">
            {loadError}
          </div>
        )}

        {isLoading ? (
          <p className="muted-text">Loading leave requests...</p>
        ) : leaves.length === 0 ? (
          <div className="empty-state">
            You have not submitted any leave requests yet.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Type</th>
                  <th>Reason</th>
                  <th>Status</th>
                  <th>Admin Remarks</th>
                </tr>
              </thead>
              <tbody>
                {leaves.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.leave_date}</strong>
                    </td>
                    <td>
                      {formatLeavePeriodRange(
                        item.leave_type,
                        item.start_period,
                        item.end_period
                      )}
                    </td>
                    <td>{item.reason || "—"}</td>
                    <td>
                      <span
                        className={`badge ${getStatusBadgeClass(item.status)}`}
                      >
                        {getStatusLabel(item)}
                      </span>
                    </td>
                    <td>
                      {item.admin_remarks ||
                        (item.status === "AUTO_ACTIVE"
                          ? item.admin_acknowledged === 1
                            ? "Audit Acknowledged ✓"
                            : "Pending Audit Ack"
                          : "—")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
