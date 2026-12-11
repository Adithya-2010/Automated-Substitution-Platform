import { Fragment, useEffect, useState } from "react";
import {
  acknowledgeSubstitution,
  getDailyTimetable,
  getMySubstitutions,
  getWeeklyTimetable,
} from "../api";
import { BREAK_AFTER_PERIOD, getPeriodInfo } from "../constants/schedule";
import WeeklyTimetableGrid from "./WeeklyTimetableGrid";

function toLocalIsoDate(dateObj) {
  const year = dateObj.getFullYear();
  const month = String(dateObj.getMonth() + 1).padStart(2, "0");
  const day = String(dateObj.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function getDefaultWeekdayDate() {
  const d = new Date();
  const day = d.getDay(); // 0=Sun, 6=Sat
  if (day === 6) {
    d.setDate(d.getDate() + 2);
  } else if (day === 0) {
    d.setDate(d.getDate() + 1);
  }
  return toLocalIsoDate(d);
}

function shiftIsoDate(isoDate, deltaDays) {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  dt.setDate(dt.getDate() + deltaDays);
  return toLocalIsoDate(dt);
}

export default function DailyTimetablePage() {
  const [viewMode, setViewMode] = useState(() =>
    typeof window !== "undefined" && window.innerWidth <= 768
      ? "daily"
      : "weekly"
  );
  const [selectedDate, setSelectedDate] = useState(getDefaultWeekdayDate);

  const [weeklyData, setWeeklyData] = useState(null);
  const [isLoadingWeekly, setIsLoadingWeekly] = useState(true);
  const [weeklyError, setWeeklyError] = useState("");

  const [schedule, setSchedule] = useState(null);
  const [isLoadingDaily, setIsLoadingDaily] = useState(true);
  const [dailyError, setDailyError] = useState("");

  const [mySubs, setMySubs] = useState([]);
  const [isLoadingSubs, setIsLoadingSubs] = useState(true);
  const [subError, setSubError] = useState("");
  const [ackMessage, setAckMessage] = useState("");
  const [ackingId, setAckingId] = useState(null);

  async function loadMySubstitutions() {
    setIsLoadingSubs(true);
    setSubError("");
    try {
      const data = await getMySubstitutions();
      setMySubs(data);
    } catch (err) {
      setSubError(err.message || "Failed to load assigned substitutions.");
    } finally {
      setIsLoadingSubs(false);
    }
  }

  useEffect(() => {
    loadMySubstitutions();
  }, []);

  async function handleAcknowledge(subId) {
    setSubError("");
    setAckMessage("");
    setAckingId(subId);
    try {
      await acknowledgeSubstitution(subId);
      setAckMessage("Substitution duty acknowledged.");
      await loadMySubstitutions();
    } catch (err) {
      setSubError(err.message || "Could not acknowledge substitution.");
    } finally {
      setAckingId(null);
    }
  }

  useEffect(() => {
    if (viewMode !== "weekly") return;
    let cancelled = false;
    setIsLoadingWeekly(true);
    setWeeklyError("");

    getWeeklyTimetable({ date: selectedDate })
      .then((data) => {
        if (!cancelled) {
          setWeeklyData(data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setWeeklyError(err.message || "Failed to load weekly timetable.");
          setWeeklyData(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoadingWeekly(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [viewMode, selectedDate]);

  useEffect(() => {
    if (viewMode !== "daily") return;
    let cancelled = false;
    setIsLoadingDaily(true);
    setDailyError("");

    getDailyTimetable(selectedDate)
      .then((data) => {
        if (!cancelled) {
          setSchedule(data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setDailyError(err.message || "Failed to load daily timetable.");
          setSchedule(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoadingDaily(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [viewMode, selectedDate]);

  return (
    <div className="page-stack">
      {/* Assigned Substitutions & Acknowledgement */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Assigned Substitutions</h2>
            <p className="card-subtitle">
              Review and acknowledge your assigned substitution duties.
            </p>
          </div>
          {mySubs.some((s) => s.status === "ASSIGNED") && (
            <span className="badge badge-pending">
              {mySubs.filter((s) => s.status === "ASSIGNED").length} Pending
              Acknowledgement
            </span>
          )}
        </div>

        {subError && (
          <div
            className="alert-error"
            role="alert"
            style={{ marginBottom: "0.85rem" }}
          >
            {subError}
          </div>
        )}
        {ackMessage && (
          <div
            className="alert-success"
            role="status"
            style={{ marginBottom: "0.85rem" }}
          >
            {ackMessage}
          </div>
        )}

        {isLoadingSubs ? (
          <p className="muted-text">Loading assigned substitutions...</p>
        ) : mySubs.length === 0 ? (
          <div className="empty-state">
            You have no assigned substitution duties.
          </div>
        ) : (
          <>
            <div className="table-wrap daily-desktop-table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Period</th>
                    <th>Class / Section</th>
                    <th>Subject</th>
                    <th>Absent Teacher</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {mySubs.map((sub) => {
                    const isAcked = sub.status === "ACKNOWLEDGED";
                    const pInfo = getPeriodInfo(sub.period_number);
                    return (
                      <tr key={sub.id}>
                        <td>
                          <strong>{sub.sub_date}</strong>
                        </td>
                        <td>
                          <strong>Period {sub.period_number}</strong>{" "}
                          {pInfo.isCep && (
                            <span className="badge badge-cep">CEP</span>
                          )}
                          <span className="period-time-sub">{pInfo.time}</span>
                        </td>
                        <td>
                          {sub.grade} - {sub.section}
                        </td>
                        <td>{sub.subject}</td>
                        <td>{sub.absent_teacher_name}</td>
                        <td>
                          <span
                            className={`badge ${
                              isAcked ? "badge-approved" : "badge-pending"
                            }`}
                          >
                            {sub.status}
                          </span>
                        </td>
                        <td>
                          {isAcked ? (
                            <span className="muted-text">Acknowledged</span>
                          ) : (
                            <button
                              type="button"
                              className="btn btn-primary"
                              disabled={ackingId === sub.id}
                              onClick={() => handleAcknowledge(sub.id)}
                            >
                              {ackingId === sub.id
                                ? "Saving..."
                                : "Acknowledge"}
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="mobile-card-list">
              {mySubs.map((sub) => {
                const isAcked = sub.status === "ACKNOWLEDGED";
                const pInfo = getPeriodInfo(sub.period_number);
                return (
                  <div key={`m-${sub.id}`} className="mobile-period-card">
                    <div className="mobile-period-card-top">
                      <div>
                        <strong>
                          {sub.sub_date} · Period {sub.period_number}
                        </strong>{" "}
                        {pInfo.isCep && (
                          <span className="badge badge-cep">CEP</span>
                        )}
                        <div className="period-time-sub">{pInfo.time}</div>
                      </div>
                      <span
                        className={`badge ${
                          isAcked ? "badge-approved" : "badge-pending"
                        }`}
                      >
                        {isAcked ? "Acknowledged ✓" : sub.status}
                      </span>
                    </div>
                    <div className="mobile-period-card-body">
                      <strong>
                        {sub.grade} - {sub.section}
                      </strong>{" "}
                      · {sub.subject}
                      <div className="muted-text" style={{ marginTop: "0.2rem" }}>
                        Covering for {sub.absent_teacher_name}
                      </div>
                    </div>
                    {!isAcked && (
                      <button
                        type="button"
                        className="btn btn-primary btn-full mobile-ack-btn"
                        disabled={ackingId === sub.id}
                        onClick={() => handleAcknowledge(sub.id)}
                      >
                        {ackingId === sub.id ? "Saving..." : "Acknowledge Duty"}
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </>
        )}
      </section>

      <section className="card">
      <div className="card-header">
        <div>
          <h1 className="card-title">My Timetable</h1>
          <p className="card-subtitle">
            Inspect your weekly schedule, substitution assignments, and leave
            status, or switch to a single-day list.
          </p>
        </div>

        <div className="filter-tabs" role="tablist" aria-label="View mode">
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "weekly"}
            className={`nav-tab ${viewMode === "weekly" ? "active" : ""}`}
            onClick={() => setViewMode("weekly")}
          >
            Weekly Interactive Grid
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === "daily"}
            className={`nav-tab ${viewMode === "daily" ? "active" : ""}`}
            onClick={() => setViewMode("daily")}
          >
            Single Day List
          </button>
        </div>
      </div>

      {viewMode === "daily" && (
        <div className="daily-date-bar">
          <div className="daily-date-controls">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setSelectedDate((d) => shiftIsoDate(d, -1))}
            >
              &lt; Prev
            </button>
            <input
              id="daily-timetable-date"
              type="date"
              className="form-input"
              aria-label="Select Date"
              value={selectedDate}
              onChange={(e) => setSelectedDate(e.target.value)}
            />
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setSelectedDate(getDefaultWeekdayDate())}
            >
              Today
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setSelectedDate((d) => shiftIsoDate(d, 1))}
            >
              Next &gt;
            </button>
          </div>
        </div>
      )}

      {viewMode === "weekly" ? (
        <WeeklyTimetableGrid
          weeklyData={weeklyData}
          isLoading={isLoadingWeekly}
          error={weeklyError}
          onPrevWeek={() => setSelectedDate((d) => shiftIsoDate(d, -7))}
          onThisWeek={() => setSelectedDate(getDefaultWeekdayDate())}
          onNextWeek={() => setSelectedDate((d) => shiftIsoDate(d, 7))}
        />
      ) : (
        <>
          {dailyError && (
            <div className="alert-error" role="alert">
              {dailyError}
            </div>
          )}

          {isLoadingDaily ? (
            <p className="muted-text">
              Loading timetable for {selectedDate}...
            </p>
          ) : schedule?.is_holiday ? (
            <div className="empty-state" role="status">
              {schedule.reason?.includes("Non-CEP Faculty Off") ? (
                <>
                  <strong>Non-CEP Faculty Off (Special CEP-Only Saturday)</strong>
                  <div className="muted-text" style={{ marginTop: "0.35rem" }}>
                    Only CEP-qualified faculty and CEP sections are scheduled on{" "}
                    {schedule.date}.
                  </div>
                </>
              ) : schedule.reason?.includes("Weekend") ||
                schedule.reason?.includes("Non-working Saturday") ? (
                <>
                  <strong>Unconfigured Weekend ({schedule.date})</strong>
                  <div className="muted-text" style={{ marginTop: "0.35rem" }}>
                    {schedule.reason} — No classes or substitutions scheduled.
                  </div>
                </>
              ) : (
                <>
                  <strong>Declared Holiday ({schedule.date})</strong>
                  <div className="muted-text" style={{ marginTop: "0.35rem" }}>
                    {schedule.reason || "No school scheduled on this date."}
                  </div>
                </>
              )}
            </div>
          ) : !schedule?.slots || schedule.slots.length === 0 ? (
            <div className="empty-state">
              No classes scheduled for you on {selectedDate}.
            </div>
          ) : (
            <>
              {schedule.sat_mode === "CEP_ONLY" && (
                <div
                  className="alert-warning"
                  role="status"
                  style={{ marginBottom: "1rem" }}
                >
                  <strong>Special CEP-Only Working Saturday:</strong> CEP
                  Faculty &amp; Sections Only (Ends 03:10 PM).
                </div>
              )}
              <div className="table-wrap daily-desktop-table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Period</th>
                    <th>Class / Section</th>
                    <th>Subject</th>
                    <th>Status / Notes</th>
                  </tr>
                </thead>
                <tbody>
                  {schedule.slots.map((slot, idx) => {
                    const isSub = Boolean(slot.is_substitution);
                    const isOnLeave = slot.status === "ON_LEAVE";
                    const pInfo = getPeriodInfo(slot.period_number);
                    const nextSlot = schedule.slots[idx + 1];
                    const crossedBreaks = Object.entries(BREAK_AFTER_PERIOD)
                      .filter(([pNum]) => {
                        const brk = Number(pNum);
                        return (
                          slot.period_number <= brk &&
                          nextSlot &&
                          nextSlot.period_number > brk
                        );
                      })
                      .map(([, label]) => label);

                    return (
                      <Fragment key={slot.id}>
                      <tr
                        className={isOnLeave ? "row-uncovered" : undefined}
                      >
                        <td>
                          <strong>Period {slot.period_number}</strong>{" "}
                          {pInfo.isCep && (
                            <span className="badge badge-cep">CEP</span>
                          )}
                          <span className="period-time-sub">{pInfo.time}</span>
                        </td>
                        <td>
                          {slot.grade} - {slot.section}
                        </td>
                        <td>{slot.subject}</td>
                        <td>
                          {isSub ? (
                            <span className="badge badge-instructional">
                              SUBSTITUTION · Covering {slot.absent_teacher_name}
                            </span>
                          ) : isOnLeave ? (
                            <span>
                              <span className="badge badge-rejected">
                                ON LEAVE
                              </span>{" "}
                              {slot.substitute_teacher_name && (
                                <span className="muted-text">
                                  (Covered by {slot.substitute_teacher_name})
                                </span>
                              )}
                            </span>
                          ) : (
                            <span
                              className={`badge ${
                                slot.is_instructional
                                  ? "badge-instructional"
                                  : "badge-non-instructional"
                              }`}
                            >
                              {slot.is_instructional
                                ? "Instructional"
                                : "Non-Instructional"}
                            </span>
                          )}
                        </td>
                      </tr>
                      {crossedBreaks.map((brkLabel) => (
                        <tr key={`${slot.id}-${brkLabel}`} className="break-divider-row">
                          <td colSpan={4}>{brkLabel}</td>
                        </tr>
                      ))}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="mobile-card-list">
              {schedule.slots.map((slot, idx) => {
                const isSub = Boolean(slot.is_substitution);
                const isOnLeave = slot.status === "ON_LEAVE";
                const pInfo = getPeriodInfo(slot.period_number);
                const nextSlot = schedule.slots[idx + 1];
                const crossedBreaks = Object.entries(BREAK_AFTER_PERIOD)
                  .filter(([pNum]) => {
                    const brk = Number(pNum);
                    return (
                      slot.period_number <= brk &&
                      nextSlot &&
                      nextSlot.period_number > brk
                    );
                  })
                  .map(([, label]) => label);

                const matchingSub = isSub
                  ? mySubs.find(
                      (s) =>
                        s.sub_date === selectedDate &&
                        s.period_number === slot.period_number
                    )
                  : null;
                const isAcked = matchingSub?.status === "ACKNOWLEDGED";

                return (
                  <Fragment key={`m-slot-${slot.id}`}>
                    <div
                      className={`mobile-period-card ${
                        isSub
                          ? "mobile-period-card-sub"
                          : isOnLeave
                          ? "mobile-period-card-leave"
                          : ""
                      }`}
                    >
                      <div className="mobile-period-card-top">
                        <div>
                          <strong>Period {slot.period_number}</strong>{" "}
                          {pInfo.isCep && (
                            <span className="badge badge-cep">CEP</span>
                          )}
                          <div className="period-time-sub">{pInfo.time}</div>
                        </div>
                        {isSub ? (
                          <span className="badge badge-published">
                            SUBSTITUTION
                          </span>
                        ) : isOnLeave ? (
                          <span className="badge badge-rejected">ON LEAVE</span>
                        ) : (
                          <span
                            className={`badge ${
                              slot.is_instructional
                                ? "badge-instructional"
                                : "badge-non-instructional"
                            }`}
                          >
                            {slot.is_instructional
                              ? "Instructional"
                              : "Non-Instructional"}
                          </span>
                        )}
                      </div>

                      <div className="mobile-period-card-body">
                        <strong>
                          {slot.grade} - {slot.section}
                        </strong>{" "}
                        · {slot.subject}
                        {isSub && (
                          <div className="muted-text" style={{ marginTop: "0.2rem" }}>
                            Covering for {slot.absent_teacher_name}
                          </div>
                        )}
                        {isOnLeave && slot.substitute_teacher_name && (
                          <div className="muted-text" style={{ marginTop: "0.2rem" }}>
                            Covered by {slot.substitute_teacher_name}
                          </div>
                        )}
                      </div>

                      {isSub && matchingSub && (
                        isAcked ? (
                          <div className="mobile-ack-done">
                            <span className="badge badge-approved">
                              Acknowledged ✓
                            </span>
                          </div>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-primary btn-full mobile-ack-btn"
                            disabled={ackingId === matchingSub.id}
                            onClick={() => handleAcknowledge(matchingSub.id)}
                          >
                            {ackingId === matchingSub.id
                              ? "Saving..."
                              : "Acknowledge Duty"}
                          </button>
                        )
                      )}
                    </div>

                    {crossedBreaks.map((brkLabel) => (
                      <div
                        key={`m-${slot.id}-${brkLabel}`}
                        className="mobile-break-banner"
                      >
                        {brkLabel}
                      </div>
                    ))}
                  </Fragment>
                );
              })}
            </div>
            </>
          )}
        </>
      )}
      </section>
    </div>
  );
}
