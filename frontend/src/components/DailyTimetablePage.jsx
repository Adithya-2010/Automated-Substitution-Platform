import { useEffect, useState } from "react";
import { getDailyTimetable } from "../api";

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

export default function DailyTimetablePage() {
  const [selectedDate, setSelectedDate] = useState(getDefaultWeekdayDate);
  const [schedule, setSchedule] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    setError("");

    getDailyTimetable(selectedDate)
      .then((data) => {
        if (!cancelled) {
          setSchedule(data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message || "Failed to load daily timetable.");
          setSchedule(null);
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
  }, [selectedDate]);

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h1 className="card-title">My Daily Timetable</h1>
          <p className="card-subtitle">
            View your scheduled periods for the selected school day.
          </p>
        </div>

        <div className="form-field" style={{ minWidth: "180px" }}>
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
      </div>

      {error && (
        <div className="alert-error" role="alert">
          {error}
        </div>
      )}

      {isLoading ? (
        <p className="muted-text">Loading timetable for {selectedDate}...</p>
      ) : schedule?.is_holiday ? (
        <div className="alert-warning" role="status">
          <strong>No School Day ({schedule.date}):</strong> {schedule.reason}
        </div>
      ) : !schedule?.slots || schedule.slots.length === 0 ? (
        <div className="empty-state">
          No classes scheduled for you on {selectedDate}.
        </div>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Period</th>
                <th>Class / Section</th>
                <th>Subject</th>
                <th>Type</th>
              </tr>
            </thead>
            <tbody>
              {schedule.slots.map((slot) => (
                <tr key={slot.id}>
                  <td>
                    <strong>Period {slot.period_number}</strong>
                  </td>
                  <td>
                    {slot.grade} - {slot.section}
                  </td>
                  <td>{slot.subject}</td>
                  <td>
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
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
