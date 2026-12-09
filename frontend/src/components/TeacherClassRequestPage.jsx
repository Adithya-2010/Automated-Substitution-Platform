import { useEffect, useState } from "react";
import {
  closeClassRequest,
  createClassRequest,
  getMyClassRequests,
} from "../api";

function getStatusBadgeClass(status) {
  return status === "OPEN" ? "badge-approved" : "badge-non-instructional";
}

function formatIsoDate(isoString) {
  if (!isoString) return "—";
  return isoString.slice(0, 10);
}

export default function TeacherClassRequestPage() {
  const [grade, setGrade] = useState("Grade 10");
  const [section, setSection] = useState("A");
  const [subject, setSubject] = useState("");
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
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitError("");
    setSubmitSuccess("");
    setIsSubmitting(true);

    try {
      await createClassRequest({
        grade: grade.trim(),
        section: section.trim(),
        subject: subject.trim(),
        reason: reason.trim(),
      });
      setSubmitSuccess(
        `Standing class request opened for ${grade.trim()} - ${section.trim()} (${subject.trim()}).`
      );
      setSubject("");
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
      <section className="card">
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
              <label className="form-label" htmlFor="cr-grade-input">
                Grade
              </label>
              <input
                id="cr-grade-input"
                type="text"
                className="form-input"
                value={grade}
                onChange={(e) => setGrade(e.target.value)}
                placeholder="e.g., Grade 10"
                required
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="cr-section-input">
                Section
              </label>
              <input
                id="cr-section-input"
                type="text"
                className="form-input"
                value={section}
                onChange={(e) => setSection(e.target.value)}
                placeholder="e.g., A"
                required
              />
            </div>

            <div className="form-field">
              <label className="form-label" htmlFor="cr-subject-input">
                Subject
              </label>
              <input
                id="cr-subject-input"
                type="text"
                className="form-input"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="e.g., Mathematics"
                required
              />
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
