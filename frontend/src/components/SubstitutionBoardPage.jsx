import { useEffect, useState } from "react";
import {
  assignSubstitution,
  generateSubstitutions,
  getSubstitutionCandidates,
  getSubstitutionMatrix,
  publishSubstitutions,
} from "../api";
import { getPeriodInfo, PERIOD_SCHEDULE } from "../constants/schedule";

function getTodayIsoDate() {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function getMatrixCellClass(slot) {
  if (slot.slot_type === "FREE") return "matrix-cell matrix-cell-free";
  if (slot.slot_type === "REGULAR") return "matrix-cell matrix-cell-regular";
  if (slot.slot_type === "ABSENT_UNCOVERED") {
    return "matrix-cell matrix-cell-uncovered";
  }
  if (slot.is_manual_override) return "matrix-cell matrix-cell-manual";
  if (slot.is_class_request) return "matrix-cell matrix-cell-class-req";
  return "matrix-cell matrix-cell-auto";
}

function escapeCsvCell(value) {
  const str = String(value ?? "");
  if (str.includes(",") || str.includes('"') || str.includes("\n")) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export default function SubstitutionBoardPage() {
  const [selectedDate, setSelectedDate] = useState(getTodayIsoDate);
  const [matrixData, setMatrixData] = useState(null);
  const [absencesOnly, setAbsencesOnly] = useState(false);

  const [isLoading, setIsLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isPublishing, setIsPublishing] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // Click-to-Override Modal state
  const [modalSlot, setModalSlot] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const [isLoadingCandidates, setIsLoadingCandidates] = useState(false);
  const [selectedSubstitute, setSelectedSubstitute] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [isAssigning, setIsAssigning] = useState(false);

  async function loadMatrix(dateStr) {
    setIsLoading(true);
    setError("");
    try {
      const data = await getSubstitutionMatrix(dateStr);
      setMatrixData(data);
    } catch (err) {
      setError(err.message || "Failed to load substitution matrix.");
      setMatrixData(null);
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    setModalSlot(null);
    setSuccess("");
    loadMatrix(selectedDate);
  }, [selectedDate]);

  async function handleRerunEngine() {
    setError("");
    setSuccess("");
    setIsGenerating(true);
    setModalSlot(null);

    try {
      const res = await generateSubstitutions(selectedDate);
      setSuccess(
        `Draft generated for ${selectedDate}: ${res.generated_count} slot(s) evaluated. Click Confirm & Publish to notify teachers.`
      );
      await loadMatrix(selectedDate);
    } catch (err) {
      setError(err.message || "Could not run substitution engine.");
    } finally {
      setIsGenerating(false);
    }
  }

  async function handlePublish() {
    setError("");
    setSuccess("");
    setIsPublishing(true);
    setModalSlot(null);

    try {
      const res = await publishSubstitutions(selectedDate);
      setSuccess(
        `Confirmed & published ${res.published_count} substitution assignment(s) for ${selectedDate}. Teachers have been notified.`
      );
      await loadMatrix(selectedDate);
    } catch (err) {
      setError(err.message || "Could not publish substitutions.");
    } finally {
      setIsPublishing(false);
    }
  }

  async function handleCellClick(row, slot) {
    if (!slot.sub_id) return;

    setModalSlot({
      subId: slot.sub_id,
      periodNumber: slot.period_number,
      grade: slot.grade,
      section: slot.section,
      subject: slot.subject,
      slotType: slot.slot_type,
      absentTeacherName: slot.absent_teacher_name || row.full_name,
      currentSubName: slot.substitute_teacher_name,
      scoreBreakdown: slot.score_breakdown,
    });
    setCandidates([]);
    setSelectedSubstitute("");
    setOverrideReason("");
    setIsLoadingCandidates(true);
    setError("");

    try {
      const res = await getSubstitutionCandidates(slot.sub_id);
      const list = res.candidates || [];
      setCandidates(list);
      if (list.length > 0) {
        setSelectedSubstitute(String(list[0].teacher_id));
      } else {
        setSelectedSubstitute("__UNCOVERED__");
      }
    } catch (err) {
      setError(err.message || "Failed to load eligible candidates.");
    } finally {
      setIsLoadingCandidates(false);
    }
  }

  async function handleConfirmOverride(event) {
    event.preventDefault();
    if (!modalSlot) return;

    setError("");
    setSuccess("");
    setIsAssigning(true);

    const subTeacherId =
      selectedSubstitute === "__UNCOVERED__" || selectedSubstitute === ""
        ? null
        : Number(selectedSubstitute);

    try {
      await assignSubstitution(
        modalSlot.subId,
        subTeacherId,
        overrideReason.trim() || null
      );
      setSuccess(
        subTeacherId === null
          ? `Period ${modalSlot.periodNumber} (${modalSlot.grade}-${modalSlot.section}) marked as UNCOVERED.`
          : `Override saved for Period ${modalSlot.periodNumber} (${modalSlot.grade}-${modalSlot.section}).`
      );
      setModalSlot(null);
      await loadMatrix(selectedDate);
    } catch (err) {
      setError(err.message || "Failed to save manual override.");
    } finally {
      setIsAssigning(false);
    }
  }

  function handleExportCsv() {
    const roster = matrixData?.roster || [];
    const headers = [
      "Date",
      "Period",
      "Class",
      "Subject",
      "Absent Teacher",
      "Substitute Teacher",
      "Status",
      "Match Reason / Score",
    ];
    const csvRows = [headers.join(",")];
    for (const item of roster) {
      csvRows.push(
        [
          item.sub_date,
          `Period ${item.period_number}`,
          `${item.grade} - ${item.section}`,
          item.subject,
          item.absent_teacher_name,
          item.substitute_teacher_name || "UNASSIGNED",
          item.status,
          item.score_breakdown || "",
        ]
          .map(escapeCsvCell)
          .join(",")
      );
    }

    const blob = new Blob([csvRows.join("\n")], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `substitution_roster_${selectedDate}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  const allRows = matrixData?.rows || [];
  const visibleRows = absencesOnly
    ? allRows.filter((r) => r.is_absent)
    : allRows;
  const roster = matrixData?.roster || [];

  const totalFaculty = allRows.length;
  const absentCount = allRows.filter((r) => r.is_absent).length;
  const periodsToCover = roster.length;
  const unassignedPeriods = roster.filter(
    (r) => r.status === "UNCOVERED"
  ).length;
  const unpublishedAssignedCount = roster.filter(
    (r) =>
      (r.status === "ASSIGNED" || r.status === "ACKNOWLEDGED") &&
      !r.is_published
  ).length;
  const hasPublishedSlots = roster.some((r) => r.is_published === 1);
  const visiblePeriods = PERIOD_SCHEDULE.slice(
    0,
    matrixData?.periods_count || 11
  );

  return (
    <div className="page-stack">
      <section className="card no-print" data-demo="substitution-board">
        <div className="card-header sub-board-header">
          <div className="sub-board-title-block">
            <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
              <h1 className="card-title">Substitution Board</h1>
              {roster.length > 0 && (
                <span
                  className={`badge ${
                    unpublishedAssignedCount > 0 || !hasPublishedSlots
                      ? "badge-pending"
                      : "badge-published"
                  }`}
                >
                  {unpublishedAssignedCount > 0 || !hasPublishedSlots
                    ? "DRAFT (Unpublished)"
                    : "PUBLISHED"}
                </span>
              )}
            </div>
            <p className="card-subtitle">
              Interactive faculty matrix, automated resolution, and
              click-to-override controls.
            </p>
          </div>

          <div className="button-row sub-board-actions">
            <div className="form-field sub-board-date-field" style={{ minWidth: "165px" }}>
              <label className="form-label" htmlFor="sub-board-date">
                Target Date
              </label>
              <input
                id="sub-board-date"
                type="date"
                className="form-input"
                value={selectedDate}
                onChange={(e) => setSelectedDate(e.target.value)}
              />
            </div>

            <button
              type="button"
              className="btn btn-secondary sub-board-rerun-btn"
              style={{ alignSelf: "flex-end" }}
              disabled={isGenerating || isPublishing || isLoading}
              onClick={handleRerunEngine}
            >
              {isGenerating ? "Running Engine..." : "Re-run Engine for Date"}
            </button>

            <button
              type="button"
              className="btn btn-success sub-board-publish-btn"
              data-demo="publish-btn"
              style={{ alignSelf: "flex-end" }}
              disabled={
                unpublishedAssignedCount === 0 ||
                isPublishing ||
                isGenerating ||
                isLoading
              }
              onClick={handlePublish}
            >
              {isPublishing ? "Publishing..." : "Confirm & Publish"}
            </button>

            <button
              type="button"
              className="btn btn-secondary"
              style={{ alignSelf: "flex-end" }}
              disabled={roster.length === 0}
              onClick={handleExportCsv}
            >
              Export CSV
            </button>

            <button
              type="button"
              className="btn btn-secondary"
              data-demo="print-btn"
              style={{ alignSelf: "flex-end" }}
              disabled={roster.length === 0}
              onClick={() => window.print()}
            >
              Print Daily Roster
            </button>
          </div>
        </div>

        {/* 4 KPI Cards */}
        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-card-label">Total Faculty</div>
            <div className="kpi-card-value">{totalFaculty}</div>
          </div>
          <div
            className={`kpi-card ${absentCount > 0 ? "kpi-card-warning" : ""}`}
          >
            <div className="kpi-card-label">Absent Count</div>
            <div className="kpi-card-value">{absentCount}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-card-label">Periods to Cover</div>
            <div className="kpi-card-value">{periodsToCover}</div>
          </div>
          <div
            className={`kpi-card ${
              unassignedPeriods > 0 ? "kpi-card-danger" : ""
            }`}
          >
            <div className="kpi-card-label">Unassigned Periods</div>
            <div className="kpi-card-value">{unassignedPeriods}</div>
          </div>
        </div>

        {/* Color-coded Resolution Legend */}
        <div className="legend-row" aria-label="Resolution legend">
          <span className="legend-item">
            <span
              className="legend-swatch"
              style={{ backgroundColor: "#f0fdf4", borderColor: "#86efac" }}
            />
            Automated Match
          </span>
          <span className="legend-item">
            <span
              className="legend-swatch"
              style={{ backgroundColor: "#f0fdfa", borderColor: "#5eead4" }}
            />
            Open Class Request Priority
          </span>
          <span className="legend-item">
            <span
              className="legend-swatch"
              style={{ backgroundColor: "#fdf4ff", borderColor: "#e879f9" }}
            />
            Manual Override
          </span>
          <span className="legend-item">
            <span
              className="legend-swatch"
              style={{ backgroundColor: "#fef2f2", borderColor: "#f87171" }}
            />
            Unassigned / Alert
          </span>
          <span className="legend-item">
            <span
              className="legend-swatch"
              style={{ backgroundColor: "#f8fafc", borderColor: "#e2e8f0" }}
            />
            Regular Class
          </span>
          <span className="legend-item">
            <span
              className="legend-swatch"
              style={{ backgroundColor: "#ffffff" }}
            />
            Free
          </span>
        </div>

        {error && (
          <div
            className="alert-error"
            role="alert"
            style={{ marginBottom: "1rem" }}
          >
            {error}
          </div>
        )}

        {success && (
          <div
            className="alert-success"
            role="status"
            style={{ marginBottom: "1rem" }}
          >
            {success}
          </div>
        )}

        {matrixData?.is_holiday && (
          <div
            className="alert-warning"
            role="status"
            style={{ marginBottom: "1rem" }}
          >
            <strong>Non-School Day ({matrixData.date}):</strong>{" "}
            {matrixData.holiday_reason}
          </div>
        )}

        {!matrixData?.is_holiday && matrixData?.sat_mode === "CEP_ONLY" && (
          <div
            className="alert-warning"
            role="status"
            style={{ marginBottom: "1rem" }}
          >
            <strong>
              Special CEP-Only Working Saturday — CEP Faculty &amp; Sections
              Only (Ends 03:10 PM)
            </strong>
          </div>
        )}

        <div
          className="card-header"
          style={{ marginTop: "0.5rem", marginBottom: "0.75rem" }}
        >
          <h2 className="card-title" style={{ fontSize: "1.08rem" }}>
            Interactive Master Timetable Matrix
          </h2>

          <div className="filter-tabs">
            <button
              type="button"
              className={`nav-tab ${absencesOnly ? "active" : ""}`}
              onClick={() => setAbsencesOnly((prev) => !prev)}
            >
              {absencesOnly
                ? "Filter: Absences Only"
                : "Show All Faculty"}
            </button>
          </div>
        </div>

        {isLoading ? (
          <p className="muted-text">
            Loading faculty matrix for {selectedDate}...
          </p>
        ) : visibleRows.length === 0 ? (
          <div className="empty-state">
            {absencesOnly
              ? `No absent faculty recorded on ${selectedDate}.`
              : "No faculty members found."}
          </div>
        ) : (
          <div className="matrix-wrap">
            <table className="matrix-table">
              <thead>
                <tr>
                  <th className="matrix-sticky-col">Faculty Member</th>
                  {visiblePeriods.map((pInfo) => (
                    <th key={pInfo.periodNumber}>
                      <div>
                        {pInfo.label}{" "}
                        {pInfo.isCep && (
                          <span className="badge badge-cep">CEP</span>
                        )}
                      </div>
                      <span className="period-time-sub">{pInfo.time}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visibleRows.map((row) => (
                  <tr
                    key={row.teacher_id}
                    className={row.is_absent ? "matrix-row-absent" : undefined}
                  >
                    <td className="matrix-sticky-col">
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: "0.4rem",
                          flexWrap: "wrap",
                        }}
                      >
                        <strong>{row.full_name}</strong>
                        {row.is_cep_qualified && (
                          <span className="badge badge-cep">CEP</span>
                        )}
                        {row.is_absent && (
                          <span className="badge badge-rejected">ON LEAVE</span>
                        )}
                      </div>
                      <div className="muted-text" style={{ fontSize: "0.75rem" }}>
                        {row.email}
                      </div>
                    </td>

                    {row.periods.map((slot) => {
                      const isClickable = Boolean(slot.sub_id);
                      const cellClass = `${getMatrixCellClass(slot)} ${
                        isClickable ? "matrix-cell-clickable" : ""
                      }`;

                      if (slot.slot_type === "FREE") {
                        return (
                          <td key={slot.period_number}>
                            <div className={cellClass}>FREE</div>
                          </td>
                        );
                      }

                      if (slot.slot_type === "REGULAR") {
                        return (
                          <td key={slot.period_number}>
                            <div className={cellClass}>
                              <span className="matrix-cell-title">
                                {slot.grade}-{slot.section}
                              </span>
                              <span className="matrix-cell-sub">
                                {slot.subject}
                              </span>
                            </div>
                          </td>
                        );
                      }

                      return (
                        <td key={slot.period_number}>
                          <button
                            type="button"
                            className={cellClass}
                            disabled={!isClickable}
                            onClick={() => handleCellClick(row, slot)}
                            title={
                              isClickable
                                ? "Click to override or reassign substitute"
                                : undefined
                            }
                          >
                            <span className="matrix-cell-title">
                              {slot.grade}-{slot.section} · {slot.subject}
                            </span>
                            {slot.slot_type === "ABSENT_UNCOVERED" ? (
                              <span className="matrix-cell-sub">
                                <strong>UNASSIGNED</strong>
                              </span>
                            ) : slot.slot_type === "ABSENT_COVERED" ? (
                              <span className="matrix-cell-sub">
                                ↳ {slot.substitute_teacher_name}
                                {slot.sub_status === "ACKNOWLEDGED"
                                  ? " ✓"
                                  : ""}
                              </span>
                            ) : (
                              <span className="matrix-cell-sub">
                                [SUB] for {slot.absent_teacher_name}
                                {slot.sub_status === "ACKNOWLEDGED"
                                  ? " ✓"
                                  : ""}
                              </span>
                            )}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Official Daily Substitution Assignments Roster */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              Official Daily Substitution Assignments Roster
            </h2>
            <p className="card-subtitle">
              Date: <strong>{selectedDate}</strong> · Total Assignments:{" "}
              <strong>{roster.length}</strong>
            </p>
          </div>
        </div>

        {roster.length === 0 ? (
          <div className="empty-state">
            No substitution assignments recorded for{" "}
            <strong>{selectedDate}</strong>.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table print-roster-table">
              <thead>
                <tr>
                  <th>Period</th>
                  <th>Class / Section</th>
                  <th>Absent Teacher</th>
                  <th>Relief / Substitute Teacher</th>
                  <th>Subject</th>
                  <th className="no-print-col">Match Reason / Score</th>
                  <th className="no-print-col">Publish Status</th>
                  <th className="print-only-col">Teacher Sign</th>
                </tr>
              </thead>
              <tbody>
                {roster.map((item) => {
                  const isUncovered = item.status === "UNCOVERED";
                  const pInfo = getPeriodInfo(item.period_number);
                  return (
                    <tr
                      key={item.id}
                      className={isUncovered ? "row-uncovered" : undefined}
                    >
                      <td>
                        <strong>Period {item.period_number}</strong>{" "}
                        {pInfo.isCep && (
                          <span className="badge badge-cep">CEP</span>
                        )}
                        <span className="period-time-sub">{pInfo.time}</span>
                      </td>
                      <td>
                        {item.grade} - {item.section}
                      </td>
                      <td>{item.absent_teacher_name}</td>
                      <td className="print-roster-sub-cell">
                        {isUncovered ? (
                          <span className="badge badge-rejected">
                            UNCOVERED
                          </span>
                        ) : (
                          <span className="print-roster-sub-assigned">
                            <strong>{item.substitute_teacher_name}</strong>{" "}
                            {item.status === "ACKNOWLEDGED" && (
                              <span className="badge badge-approved">
                                ACKNOWLEDGED ✓
                              </span>
                            )}{" "}
                            {item.is_class_request === 1 && (
                              <span className="badge badge-class-request">
                                CLASS REQUEST
                              </span>
                            )}{" "}
                            {item.is_manual_override === 1 && (
                              <span className="badge badge-neutral">
                                Manual
                              </span>
                            )}
                          </span>
                        )}
                      </td>
                      <td>{item.subject}</td>
                      <td
                        className="no-print-col"
                        style={{ whiteSpace: "normal", minWidth: "210px" }}
                      >
                        <span className="muted-text">
                          {item.score_breakdown || "—"}
                        </span>
                      </td>
                      <td className="no-print-col">
                        <span
                          className={`badge ${
                            item.is_published === 1
                              ? "badge-published"
                              : "badge-pending"
                          }`}
                        >
                          {item.is_published === 1
                            ? "PUBLISHED"
                            : "DRAFT (Pending Publish)"}
                        </span>
                      </td>
                      <td className="print-only-col" style={{ minWidth: "120px" }}>
                        ________________
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Direct Click-to-Override Modal */}
      {modalSlot && (
        <div
          className="modal-backdrop no-print"
          role="dialog"
          aria-modal="true"
          aria-labelledby="override-modal-title"
        >
          <div className="modal-card">
            <div className="card-header" style={{ marginBottom: "0.75rem" }}>
              <div>
                <h2
                  id="override-modal-title"
                  className="card-title"
                  style={{ fontSize: "1.1rem" }}
                >
                  Override Period {modalSlot.periodNumber} — {modalSlot.grade}-
                  {modalSlot.section} ({modalSlot.subject})
                </h2>
                <p className="card-subtitle">
                  Absent Teacher: <strong>{modalSlot.absentTeacherName}</strong>{" "}
                  · Current:{" "}
                  <strong>{modalSlot.currentSubName || "UNASSIGNED"}</strong>
                </p>
              </div>
            </div>

            <form className="form-stack" onSubmit={handleConfirmOverride}>
              <div className="form-field">
                <label className="form-label" htmlFor="override-sub-select">
                  Select Substitute Teacher
                </label>
                {isLoadingCandidates ? (
                  <p className="muted-text">
                    Evaluating ranked eligible teachers...
                  </p>
                ) : (
                  <select
                    id="override-sub-select"
                    className="form-input"
                    value={selectedSubstitute}
                    onChange={(e) => setSelectedSubstitute(e.target.value)}
                  >
                    {candidates.map((cand) => (
                      <option
                        key={cand.teacher_id}
                        value={String(cand.teacher_id)}
                      >
                        {cand.full_name} — Score: {cand.score} (
                        {cand.tags.join(", ")})
                      </option>
                    ))}
                    <option value="__UNCOVERED__">
                      Mark as UNCOVERED (Unassigned)
                    </option>
                  </select>
                )}
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="override-reason-input">
                  Override Reason (Optional)
                </label>
                <input
                  id="override-reason-input"
                  type="text"
                  className="form-input"
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  placeholder="e.g., Requested by department head"
                  maxLength={200}
                />
              </div>

              <div className="button-row modal-footer-actions" style={{ justifyContent: "flex-end" }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={isAssigning}
                  onClick={() => setModalSlot(null)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={isAssigning || isLoadingCandidates}
                >
                  {isAssigning ? "Saving..." : "Confirm Override"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
