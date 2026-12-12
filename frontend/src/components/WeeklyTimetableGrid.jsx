import { Fragment, useEffect, useState } from "react";
import {
  BREAK_AFTER_PERIOD,
  getPeriodInfo,
  PERIOD_SCHEDULE,
} from "../constants/schedule";

function getCellClass(slot, day) {
  if (day?.is_holiday) {
    return day.holiday_name === "Non-working Saturday"
      ? "cell-free"
      : "cell-holiday";
  }
  if (!slot) return "cell-free";
  if (slot.status === "SUBSTITUTION") return "cell-substitution";
  if (slot.status === "ON_LEAVE") return "cell-on-leave";
  if (slot.status === "NON_INSTRUCTIONAL") return "cell-non-instructional";
  return "cell-regular";
}

function getStatusBadge(status) {
  switch (status) {
    case "SUBSTITUTION":
      return { label: "SUBSTITUTION", cls: "badge-instructional" };
    case "ON_LEAVE":
      return { label: "ON LEAVE", cls: "badge-rejected" };
    case "NON_INSTRUCTIONAL":
      return { label: "NON-INSTRUCTIONAL", cls: "badge-non-instructional" };
    case "REGULAR":
      return { label: "REGULAR", cls: "badge-approved" };
    default:
      return { label: "FREE", cls: "badge-neutral" };
  }
}

export default function WeeklyTimetableGrid({
  weeklyData,
  isLoading,
  error,
  onPrevWeek,
  onThisWeek,
  onNextWeek,
}) {
  const [selectedCell, setSelectedCell] = useState(null);

  useEffect(() => {
    setSelectedCell(null);
  }, [weeklyData?.week_start]);

  const days = weeklyData?.days || [];

  return (
    <div>
      <div className="week-toolbar">
        <div className="week-range-label">
          {weeklyData
            ? `Week: ${weeklyData.week_start} (Mon) to ${weeklyData.week_end} (Sat)`
            : "Weekly Schedule"}
        </div>

        <div className="button-row">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onPrevWeek}
            disabled={isLoading}
          >
            &lt; Previous Week
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onThisWeek}
            disabled={isLoading}
          >
            This Week
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onNextWeek}
            disabled={isLoading}
          >
            Next Week &gt;
          </button>
        </div>
      </div>

      <div className="legend-row" aria-label="Schedule color legend">
        <span className="legend-item">
          <span
            className="legend-swatch"
            style={{ backgroundColor: "#f0fdf4" }}
          />
          Regular
        </span>
        <span className="legend-item">
          <span
            className="legend-swatch"
            style={{ backgroundColor: "#eff6ff" }}
          />
          Substitution
        </span>
        <span className="legend-item">
          <span
            className="legend-swatch"
            style={{ backgroundColor: "#fef2f2" }}
          />
          On Leave
        </span>
        <span className="legend-item">
          <span
            className="legend-swatch"
            style={{ backgroundColor: "#f1f5f9" }}
          />
          Non-Instructional
        </span>
        <span className="legend-item">
          <span
            className="legend-swatch"
            style={{ backgroundColor: "#fffbeb" }}
          />
          Holiday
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

      {isLoading ? (
        <p className="muted-text">Loading weekly timetable...</p>
      ) : days.length === 0 ? (
        <div className="empty-state">No weekly timetable data available.</div>
      ) : (
        <div className="weekly-grid-wrap">
          <table className="weekly-grid-table">
            <thead>
              <tr>
                <th className="period-col-header">Period</th>
                {days.map((day) => (
                  <th
                    key={day.date}
                    className={
                      day.is_holiday &&
                      day.holiday_name !== "Non-working Saturday"
                        ? "holiday-col-header"
                        : undefined
                    }
                  >
                    <div>{day.day_name}</div>
                    <div className="muted-text" style={{ fontWeight: 500 }}>
                      {day.date}
                    </div>
                    {day.sat_mode === "CEP_ONLY" && !day.is_holiday && (
                      <div style={{ marginTop: "0.25rem" }}>
                        <span className="badge badge-cep">CEP-Only Sat</span>
                      </div>
                    )}
                    {day.sat_mode === "REGULAR" && !day.is_holiday && (
                      <div style={{ marginTop: "0.25rem" }}>
                        <span className="badge badge-instructional">
                          Regular Sat
                        </span>
                      </div>
                    )}
                    {day.is_holiday && (
                      <div style={{ marginTop: "0.25rem" }}>
                        <span
                          className={`badge ${
                            day.holiday_name === "Non-working Saturday"
                              ? "badge-neutral"
                              : "badge-pending"
                          }`}
                        >
                          {day.holiday_name === "Non-working Saturday"
                            ? "Weekend / Off"
                            : day.holiday_name || "Holiday"}
                        </span>
                      </div>
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {PERIOD_SCHEDULE.map((pInfo) => {
                const period = pInfo.periodNumber;
                const breakLabel = BREAK_AFTER_PERIOD[period];
                return (
                <Fragment key={period}>
                <tr>
                  <td className="period-row-label">
                    <div>
                      {pInfo.label}{" "}
                      {pInfo.isCep && (
                        <span className="badge badge-cep">CEP</span>
                      )}
                    </div>
                    <span className="period-time-sub">{pInfo.time}</span>
                  </td>
                  {days.map((day) => {
                    const matchingSlots = day.slots.filter(
                      (s) => s.period_number === period
                    );
                    const primarySlot = matchingSlots[0] || null;
                    const cellKey = `${day.date}-${period}`;
                    const isSelected = selectedCell?.cellKey === cellKey;
                    const cellClass = getCellClass(primarySlot, day);

                    return (
                      <td key={cellKey}>
                        <button
                          type="button"
                          className={`grid-cell-btn ${cellClass} ${
                            isSelected ? "selected" : ""
                          }`}
                          onClick={() =>
                            setSelectedCell({
                              cellKey,
                              day,
                              period,
                              slot: primarySlot,
                            })
                          }
                        >
                          {day.is_holiday ? (
                            day.holiday_name === "Non-working Saturday" ? (
                              <span className="cell-meta">Weekend / Off</span>
                            ) : (
                              <>
                                <span className="cell-subject">Holiday</span>
                                <span className="cell-meta">
                                  {day.holiday_name || "No School"}
                                </span>
                              </>
                            )
                          ) : !primarySlot ? (
                            <span className="cell-meta">FREE</span>
                          ) : (
                            <>
                              <span className="cell-subject">
                                {primarySlot.subject}
                              </span>
                              <span className="cell-meta">
                                {primarySlot.grade} - {primarySlot.section}
                              </span>
                              {primarySlot.status === "SUBSTITUTION" && (
                                <span
                                  className="badge badge-instructional"
                                  style={{ alignSelf: "flex-start" }}
                                >
                                  SUB · Covering{" "}
                                  {primarySlot.absent_teacher_name}
                                </span>
                              )}
                              {primarySlot.status === "ON_LEAVE" && (
                                <span
                                  className="badge badge-rejected"
                                  style={{ alignSelf: "flex-start" }}
                                >
                                  ON LEAVE
                                  {primarySlot.substitute_teacher_name
                                    ? ` · Sub: ${primarySlot.substitute_teacher_name}`
                                    : ""}
                                </span>
                              )}
                              {primarySlot.status === "NON_INSTRUCTIONAL" && (
                                <span
                                  className="badge badge-non-instructional"
                                  style={{ alignSelf: "flex-start" }}
                                >
                                  Non-Instr.
                                </span>
                              )}
                            </>
                          )}
                        </button>
                      </td>
                    );
                  })}
                </tr>
                {breakLabel && (
                  <tr className="break-divider-row">
                    <td colSpan={days.length + 1}>{breakLabel}</td>
                  </tr>
                )}
                </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {selectedCell && (
        <div
          className="inspector-card"
          role="region"
          aria-label="Period Inspector"
        >
          <div className="card-header" style={{ marginBottom: "0.25rem" }}>
            <div>
              <h3 className="card-title" style={{ fontSize: "1.05rem" }}>
                Period Inspector — {selectedCell.day.day_name} (
                {selectedCell.day.date}) · Period {selectedCell.period} (
                {getPeriodInfo(selectedCell.period).time})
              </h3>
            </div>
            <div className="button-row">
              {(() => {
                const badge = selectedCell.day.is_holiday
                  ? { label: "HOLIDAY", cls: "badge-pending" }
                  : getStatusBadge(selectedCell.slot?.status);
                return <span className={`badge ${badge.cls}`}>{badge.label}</span>;
              })()}
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setSelectedCell(null)}
              >
                Close
              </button>
            </div>
          </div>

          {selectedCell.day.is_holiday ? (
            <p className="muted-text" style={{ margin: "0.5rem 0 0" }}>
              Declared Holiday:{" "}
              <strong>{selectedCell.day.holiday_name || "No School Day"}</strong>
            </p>
          ) : !selectedCell.slot ? (
            <p className="muted-text" style={{ margin: "0.5rem 0 0" }}>
              Free period — no regular class or substitution scheduled.
            </p>
          ) : (
            <div className="inspector-grid">
              <div>
                <div className="inspector-item-label">Subject</div>
                <div className="inspector-item-value">
                  {selectedCell.slot.subject}
                </div>
              </div>
              <div>
                <div className="inspector-item-label">Class / Section</div>
                <div className="inspector-item-value">
                  {selectedCell.slot.grade} - {selectedCell.slot.section}
                </div>
              </div>
              <div>
                <div className="inspector-item-label">
                  {selectedCell.slot.is_substitution
                    ? "Absent Teacher"
                    : "Regular Teacher"}
                </div>
                <div className="inspector-item-value">
                  {selectedCell.slot.is_substitution
                    ? selectedCell.slot.absent_teacher_name
                    : selectedCell.slot.teacher_name}
                </div>
              </div>
              <div>
                <div className="inspector-item-label">Assigned Substitute</div>
                <div className="inspector-item-value">
                  {selectedCell.slot.substitute_teacher_name || "—"}
                </div>
              </div>
              <div>
                <div className="inspector-item-label">Instructional Flag</div>
                <div className="inspector-item-value">
                  {selectedCell.slot.is_instructional
                    ? "Instructional"
                    : "Non-Instructional"}
                </div>
              </div>
              <div>
                <div className="inspector-item-label">Leave / Match Notes</div>
                <div className="inspector-item-value" style={{ fontWeight: 500 }}>
                  {selectedCell.slot.score_breakdown ||
                    (selectedCell.slot.status === "ON_LEAVE"
                      ? "Teacher on approved leave"
                      : "Standard scheduled period")}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
