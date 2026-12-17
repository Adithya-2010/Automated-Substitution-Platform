import { useEffect, useState } from "react";
import {
  closeClassRequest,
  createClassRequest,
  getMyClassRequests,
  getTimetableOptions,
} from "../api";

function getStatusBadgeClass(status) {
  return status === "OPEN" ? "badge-approved" : "badge-non-instructional";
}

function formatIsoDate(isoString) {
  if (!isoString) return "—";
  return isoString.slice(0, 10);
}

export default function TeacherClassRequestPage() {
  const [options, setOptions] = useState({
    grades: [],
    sections: [],
    subjects: [],
  });
  const [grade, setGrade] = useState("");
  const [customGrade, setCustomGrade] = useState("");
  const [section, setSection] = useState("");
  const [customSection, setCustomSection] = useState("");
  const [subject, setSubject] = useState("");
  const [customSubject, setCustomSubject] = useState("");
  const [reason, setReason] = useState("");

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [submitSuccess, setSubmitSuccess] = useState("");

  const [requests, setRequests] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [closingId, setClosingId] = useState(null);

  async function loadMyClassRequests() {
    setIsLoading(true);
    setLoadError("");
    try {
      const data = await getMyClassRequests();
      setRequests(data);
    } catch (err) {
      setLoadError(err.message || "Failed to load your class requests.");
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    loadMyClassRequests();
    getTimetableOptions()
      .then((data) => {
        const grades = [...(data.grades || [])].sort((a, b) => {
          const numA = Number(String(a).replace(/\D+/g, ""));
          const numB = Number(String(b).replace(/\D+/g, ""));
          if (!Number.isNaN(numA) && !Number.isNaN(numB) && numA !== numB) {
            return numA - numB;
          }
          return String(a).localeCompare(String(b));
        });
        const sections = [...(data.sections || [])].sort((a, b) =>
          String(a).localeCompare(String(b))
        );
        const subjects = [...(data.subjects || [])].sort((a, b) =>
          String(a).localeCompare(String(b))
        );
        setOptions({ grades, sections, subjects });
        setGrade(grades[0] || "__CUSTOM__");
        setSection(sections[0] || "__CUSTOM__");
        setSubject(subjects[0] || "__CUSTOM__");
      })
      .catch(() => {
        setGrade("__CUSTOM__");
        setSection("__CUSTOM__");
        setSubject("__CUSTOM__");
      });
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitError("");
    setSubmitSuccess("");

    const resolvedGrade = (grade === "__CUSTOM__" ? customGrade : grade).trim();
    const resolvedSection = (
      section === "__CUSTOM__" ? customSection : section
    ).trim();
    const resolvedSubject = (
      subject === "__CUSTOM__" ? customSubject : subject
    ).trim();

    if (!resolvedGrade || !resolvedSection || !resolvedSubject) {
      setSubmitError("Grade, section, and subject are required.");
      return;
    }

    setIsSubmitting(true);
    try {
      await createClassRequest({
        grade: resolvedGrade,
        section: resolvedSection,
        subject: resolvedSubject,
        reason: reason.trim(),
      });
      setSubmitSuccess(
        `Standing class request opened for ${resolvedGrade} - ${resolvedSection} (${resolvedSubject}).`
      );
      setCustomGrade("");
      setCustomSection("");
      setCustomSubject("");
      setReason("");
      await loadMyClassRequests();
    } catch (err) {
      setSubmitError(err.message || "Could not submit class request.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleClose(requestId) {
    setLoadError("");
    setSubmitSuccess("");
    setClosingId(requestId);
    try {
      await closeClassRequest(requestId);
      setSubmitSuccess(`Class request #${requestId} closed.`);
      await loadMyClassRequests();
    } catch (err) {
      setLoadError(err.message || "Could not close class request.");
    } finally {
      setClosingId(null);
    }
  }

  return (
    <div className="page-stack">
      <section className="card" data-demo="class-requests">
        <div className="card-header">
          <div>
            <h1 className="card-title">Request Extra Class</h1>
            <p className="card-subtitle">
              Open a standing class request for a target grade, section, and
              subject. Open requests receive priority consideration when
              substitutions are generated.
            </p>
          </div>
        </div>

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
              <label className="form-label" htmlFor="cr-grade-select">
                Grade
              </label>
              <select
                id="cr-grade-select"
                className="form-input"
                value={grade}
                onChange={(e) => setGrade(e.target.value)}
                required
              >
                {options.grades.map((g) => (
                  <option key={g} value={g}>
                    {g}
                  </option>
                ))}
                <option value="__CUSTOM__">Custom / Other...</option>
              </select>
              {grade === "__CUSTOM__" && (
                <input
                  type="text"
                  className="form-input"
                  value={customGrade}
                  onChange={(e) => setCustomGrade(e.target.value)}
                  placeholder="Enter grade (e.g., Grade 11)"
                  aria-label="Custom grade"
                  required
                />
              )}
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="cr-section-select">
                Section
              </label>
              <select
                id="cr-section-select"
                className="form-input"
                value={section}
                onChange={(e) => setSection(e.target.value)}
                required
              >
                {options.sections.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
                <option value="__CUSTOM__">Custom / Other...</option>
              </select>
              {section === "__CUSTOM__" && (
                <input
                  type="text"
                  className="form-input"
                  value={customSection}
                  onChange={(e) => setCustomSection(e.target.value)}
                  placeholder="Enter section (e.g., D)"
                  aria-label="Custom section"
                  required
                />
              )}
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="cr-subject-select">
                Subject
              </label>
              <select
                id="cr-subject-select"
                className="form-input"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                required
              >
                {options.subjects.map((sub) => (
                  <option key={sub} value={sub}>
                    {sub}
                  </option>
                ))}
                <option value="__CUSTOM__">Custom / Other...</option>
              </select>
              {subject === "__CUSTOM__" && (
                <input
                  type="text"
                  className="form-input"
                  value={customSubject}
                  onChange={(e) => setCustomSubject(e.target.value)}
                  placeholder="Enter subject (e.g., Mathematics)"
                  aria-label="Custom subject"
                  required
                />
              )}
            </div>
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="cr-reason-input">
              Reason / Syllabus Note (Optional)
            </label>
            <textarea
              id="cr-reason-input"
              className="form-input"
              rows={2}
              maxLength={300}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="e.g., Need extra periods to finish algebra revision"
            />
          </div>

          <div>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={isSubmitting}
            >
              {isSubmitting ? "Opening..." : "Open Class Request"}
            </button>
          </div>
        </form>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">My Class Requests</h2>
            <p className="card-subtitle">
              Open requests stay active until you or an administrator close
              them.
            </p>
          </div>
        </div>

        {loadError && (
          <div className="alert-error" role="alert">
            {loadError}
          </div>
        )}

        {isLoading ? (
          <p className="muted-text">Loading class requests...</p>
        ) : requests.length === 0 ? (
          <div className="empty-state">
            You have not opened any class requests yet.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Class / Section</th>
                  <th>Subject</th>
                  <th>Reason</th>
                  <th>Opened</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {requests.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>
                        {item.grade} - {item.section}
                      </strong>
                    </td>
                    <td>{item.subject}</td>
                    <td>{item.reason || "—"}</td>
                    <td>{formatIsoDate(item.created_at)}</td>
                    <td>
                      <span
                        className={`badge ${getStatusBadgeClass(item.status)}`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td>
                      {item.status === "OPEN" ? (
                        <button
                          type="button"
                          className="btn btn-danger-outline"
                          disabled={closingId === item.id}
                          onClick={() => handleClose(item.id)}
                        >
                          {closingId === item.id
                            ? "Closing..."
                            : "Close Request"}
                        </button>
                      ) : (
                        <span className="muted-text">
                          Closed {formatIsoDate(item.closed_at)}
                        </span>
                      )}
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
