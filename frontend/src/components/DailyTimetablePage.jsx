import { useEffect, useState } from "react";
import {
  acknowledgeSubstitution,
  getDailyTimetable,
  getMySubstitutions,
  getWeeklyTimetable,
} from "../api";
import { getPeriodInfo } from "../constants/schedule";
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
  const [viewMode, setViewMode] = useState("weekly");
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
          <div className="table-wrap">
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

        <div className="button-row">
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

          {viewMode === "daily" && (
            <div className="form-field" style={{ minWidth: "170px" }}>
              <label className="form-label" htmlFor="daily-timetable-date">
                Select Date
              </label>
              <input
                id="daily-timetable-date"
                type="date"
                className="form-input"
                value={selectedDate}
                onChange={(e) => setSelectedDate(e.target.value)}
              />
            </div>
          )}
        </div>
      </div>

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
            <div className="alert-warning" role="status">
              <strong>No School Day ({schedule.date}):</strong>{" "}
              {schedule.reason}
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
              <div className="table-wrap">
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
                  {schedule.slots.map((slot) => {
                    const isSub = Boolean(slot.is_substitution);
                    const isOnLeave = slot.status === "ON_LEAVE";
                    const pInfo = getPeriodInfo(slot.period_number);

                    return (
                      <tr
                        key={slot.id}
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
                    );
                  })}
                </tbody>
              </table>
            </div>
            </>
          )}
        </>
      )}
      </section>
    </div>
  );
}
