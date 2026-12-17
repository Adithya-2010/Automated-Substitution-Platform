import { useEffect, useState } from "react";
import { getAnalyticsSummary } from "../api";

const LEAVE_TYPE_LABELS = {
  FULL_DAY: "Full Day",
  HALF_DAY_MORNING: "Half Day (Morning)",
  HALF_DAY_AFTERNOON: "Half Day (Afternoon)",
  PLANNED: "Planned",
  UNPLANNED: "Unplanned",
};

function escapeCsvCell(value) {
  const str = String(value ?? "");
  if (str.includes(",") || str.includes('"') || str.includes("\n")) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export default function AnalyticsPage() {
  const [fromInput, setFromInput] = useState("");
  const [toInput, setToInput] = useState("");
  const [appliedFilter, setAppliedFilter] = useState({
    startDate: "",
    endDate: "",
  });

  const [summary, setSummary] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    setError("");

    getAnalyticsSummary(appliedFilter)
      .then((data) => {
        if (!cancelled) {
          setSummary(data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message || "Failed to load analytics summary.");
          setSummary(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [appliedFilter]);

  function handleApplyFilter(event) {
    event.preventDefault();
    setAppliedFilter({ startDate: fromInput, endDate: toInput });
  }

  function handleReset() {
    setFromInput("");
    setToInput("");
    setAppliedFilter({ startDate: "", endDate: "" });
  }

  function handleExportCsv() {
    if (!summary) return;
    const { kpis, teacher_workload: workload } = summary;

    const lines = [
      "KPI Summary",
      "Metric,Value",
      `Coverage Rate,${kpis.coverage_rate}%`,
      `Assigned Slots,${kpis.assigned_count}`,
      `Standard Subs,${kpis.standard_subs_count ?? 0}`,
      `Class Request Subs,${kpis.class_request_subs_count ?? 0}`,
      `Total Slots,${kpis.total_slots}`,
      `Acknowledged Slots,${kpis.acknowledged_count}`,
      `Uncovered Slots,${kpis.uncovered_count}`,
      `Approved Leaves,${kpis.approved_leaves_count}`,
      `Active Class Requests,${kpis.open_class_requests_count}`,
      "",
      "Teacher Workload & Fairness",
      "Teacher Name,Email,Current Week Std Subs,Max Weekly Cap,Standard Subs,Class Request Subs,Total Subs (Range),Acknowledged Subs",
    ];

    for (const t of workload) {
      lines.push(
        [
          t.full_name,
          t.email,
          t.weekly_subs,
          t.max_weekly_subs,
          t.standard_subs ?? 0,
          t.class_request_subs ?? 0,
          t.total_subs,
          t.acknowledged_subs,
        ]
          .map(escapeCsvCell)
          .join(",")
      );
    }

    const blob = new Blob([lines.join("\n")], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "substitution_analytics_summary.csv";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  const kpis = summary?.kpis;
  const workload = summary?.teacher_workload || [];
  const leavesByType = summary?.leaves_by_type || [];
  const subsBySubject = summary?.subs_by_subject || [];

  return (
    <div className="page-stack">
      {/* Filter Header & KPI Cards */}
      <section className="card" data-demo="analytics-kpis">
        <div className="card-header">
          <div>
            <h1 className="card-title">Analytics &amp; Reports</h1>
            <p className="card-subtitle">
              Track coverage reliability, faculty workload fairness, leave
              patterns, and subject demand.
            </p>
          </div>

          <button
            type="button"
            className="btn btn-secondary"
            disabled={!summary || isLoading}
            onClick={handleExportCsv}
          >
            Export Summary CSV
          </button>
        </div>

        <form
          className="inline-form-row"
          style={{ marginBottom: "1.25rem" }}
          onSubmit={handleApplyFilter}
        >
          <div className="form-field" style={{ maxWidth: "190px" }}>
            <label className="form-label" htmlFor="analytics-from-date">
              From Date
            </label>
            <input
              id="analytics-from-date"
              type="date"
              className="form-input"
              value={fromInput}
              onChange={(e) => setFromInput(e.target.value)}
            />
          </div>

          <div className="form-field" style={{ maxWidth: "190px" }}>
            <label className="form-label" htmlFor="analytics-to-date">
              To Date
            </label>
            <input
              id="analytics-to-date"
              type="date"
              className="form-input"
              value={toInput}
              onChange={(e) => setToInput(e.target.value)}
            />
          </div>

          <div className="button-row">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={isLoading}
            >
              Apply Filter
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={isLoading}
              onClick={handleReset}
            >
              Reset (All Time)
            </button>
          </div>
        </form>

        {error && (
          <div
            className="alert-error"
            role="alert"
            style={{ marginBottom: "1rem" }}
          >
            {error}
          </div>
        )}

        {isLoading ? (
          <p className="muted-text">Loading analytics summary...</p>
        ) : kpis ? (
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-card-label">Coverage Rate</div>
              <div className="kpi-card-value">{kpis.coverage_rate}%</div>
            </div>

            <div className="kpi-card">
              <div className="kpi-card-label">Assigned vs. Total Slots</div>
              <div className="kpi-card-value">
                {kpis.assigned_count} / {kpis.total_slots}
              </div>
            </div>

            <div
              className={`kpi-card ${
                kpis.uncovered_count > 0 ? "kpi-card-danger" : ""
              }`}
            >
              <div className="kpi-card-label">Uncovered Slots</div>
              <div className="kpi-card-value">{kpis.uncovered_count}</div>
            </div>

            <div className="kpi-card">
              <div className="kpi-card-label">Standard vs. Class Req</div>
              <div className="kpi-card-value">
                {kpis.standard_subs_count ?? 0} /{" "}
                {kpis.class_request_subs_count ?? 0}
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-card-label">Approved Leaves</div>
              <div className="kpi-card-value">
                {kpis.approved_leaves_count}
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-card-label">Active Class Requests</div>
              <div className="kpi-card-value">
                {kpis.open_class_requests_count}
              </div>
            </div>
          </div>
        ) : null}
      </section>

      {/* Teacher Substitution Workload & Fairness */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              Teacher Substitution Workload &amp; Fairness
            </h2>
            <p className="card-subtitle">
              Current week ({summary?.week_start || "Mon"} to{" "}
              {summary?.week_end || "Fri"}) load vs. weekly cap, plus total
              coverage in the selected range.
            </p>
          </div>
        </div>

        {isLoading ? (
          <p className="muted-text">Loading teacher workload...</p>
        ) : workload.length === 0 ? (
          <div className="empty-state">No active teachers found.</div>
        ) : (
          <div className="workload-list">
            {workload.map((t) => {
              const cap = Math.max(1, t.max_weekly_subs || 6);
              const pct = Math.min(
                100,
                Math.round((t.weekly_subs / cap) * 100)
              );
              const fillClass =
                t.weekly_subs >= cap
                  ? "progress-fill progress-fill-cap"
                  : pct >= 70
                    ? "progress-fill progress-fill-warn"
                    : "progress-fill";

              return (
                <div key={t.teacher_id} className="workload-row">
                  <div className="workload-row-header">
                    <div>
                      <strong>{t.full_name}</strong>{" "}
                      <span className="muted-text">({t.email})</span>
                    </div>
                    <div className="button-row">
                      <span className="badge badge-neutral">
                        This Week: {t.weekly_subs} / {t.max_weekly_subs}
                      </span>
                      <span className="badge badge-instructional">
                        Std: {t.standard_subs ?? 0}
                      </span>
                      <span className="badge badge-cep">
                        Class Req: {t.class_request_subs ?? 0}
                      </span>
                      <span className="badge badge-approved">
                        Ack: {t.acknowledged_subs}
                      </span>
                    </div>
                  </div>
                  <div
                    className="progress-track"
                    role="progressbar"
                    aria-valuenow={t.weekly_subs}
                    aria-valuemin={0}
                    aria-valuemax={cap}
                    aria-label={`${t.full_name} weekly substitution load`}
                  >
                    <div
                      className={fillClass}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Leave Breakdown by Type & Most Covered Subjects */}
      <div className="two-col-grid">
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Leave Breakdown by Type</h2>
              <p className="card-subtitle">
                Approved leave distribution across leave categories.
              </p>
            </div>
          </div>

          {isLoading ? (
            <p className="muted-text">Loading leave breakdown...</p>
          ) : leavesByType.length === 0 ? (
            <div className="empty-state">
              No approved leaves in the selected range.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Leave Type</th>
                    <th>Approved Count</th>
                  </tr>
                </thead>
                <tbody>
                  {leavesByType.map((row) => (
                    <tr key={row.leave_type}>
                      <td>
                        <strong>
                          {LEAVE_TYPE_LABELS[row.leave_type] || row.leave_type}
                        </strong>
                      </td>
                      <td>{row.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Most Covered Subjects</h2>
              <p className="card-subtitle">
                Substitution demand grouped by subject.
              </p>
            </div>
          </div>

          {isLoading ? (
            <p className="muted-text">Loading subject demand...</p>
          ) : subsBySubject.length === 0 ? (
            <div className="empty-state">
              No substitution records in the selected range.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Subject</th>
                    <th>Substitution Slots</th>
                  </tr>
                </thead>
                <tbody>
                  {subsBySubject.map((row) => (
                    <tr key={row.subject}>
                      <td>
                        <strong>{row.subject}</strong>
                      </td>
                      <td>{row.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
