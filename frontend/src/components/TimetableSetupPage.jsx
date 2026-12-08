import { useEffect, useRef, useState } from "react";
import {
  deleteHoliday,
  getHolidays,
  getMasterTimetable,
  saveHoliday,
  uploadMasterTimetable,
} from "../api";

const DAY_NAMES = {
  1: "Monday",
  2: "Tuesday",
  3: "Wednesday",
  4: "Thursday",
  5: "Friday",
};

const SAMPLE_CSV_CONTENT = [
  "teacher_email,day_of_week,period_number,grade,section,subject,is_instructional",
  "teacher1@school.edu,1,1,Grade 10,A,Mathematics,1",
  "teacher2@school.edu,1,1,Grade 10,B,Science,1",
  "teacher3@school.edu,1,1,Grade 9,A,English,1",
  "teacher4@school.edu,1,1,Grade 9,B,History,1",
  "teacher1@school.edu,1,2,Grade 10,B,Mathematics,1",
  "teacher2@school.edu,1,2,Grade 10,A,Science,1",
  "teacher5@school.edu,5,6,Grade 9,B,Study Hall,0",
].join("\n");

export default function TimetableSetupPage() {
  const fileInputRef = useRef(null);

  const [selectedFile, setSelectedFile] = useState(null);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState("");
  const [uploadError, setUploadError] = useState("");

  const [slots, setSlots] = useState([]);
  const [isLoadingSlots, setIsLoadingSlots] = useState(true);
  const [slotsError, setSlotsError] = useState("");

  const [holidays, setHolidays] = useState([]);
  const [isLoadingHolidays, setIsLoadingHolidays] = useState(true);
  const [holidayDate, setHolidayDate] = useState("");
  const [holidayDesc, setHolidayDesc] = useState("");
  const [holidayError, setHolidayError] = useState("");
  const [holidaySuccess, setHolidaySuccess] = useState("");
  const [isSavingHoliday, setIsSavingHoliday] = useState(false);

  async function loadMasterTimetable() {
    setIsLoadingSlots(true);
    setSlotsError("");
    try {
      const data = await getMasterTimetable();
      setSlots(data);
    } catch (err) {
      setSlotsError(err.message || "Failed to load master timetable.");
    } finally {
      setIsLoadingSlots(false);
    }
  }

  async function loadHolidays() {
    setIsLoadingHolidays(true);
    setHolidayError("");
    try {
      const data = await getHolidays();
      setHolidays(data);
    } catch (err) {
      setHolidayError(err.message || "Failed to load holidays.");
    } finally {
      setIsLoadingHolidays(false);
    }
  }

  useEffect(() => {
    loadMasterTimetable();
    loadHolidays();
  }, []);

  function handleDownloadSample() {
    const blob = new Blob([SAMPLE_CSV_CONTENT], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "sample_master_timetable.csv";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  async function handleCsvUpload(event) {
    event.preventDefault();
    if (!selectedFile) {
      setUploadError("Please choose a CSV file first.");
      return;
    }

    setUploadError("");
    setUploadSuccess("");
    setIsUploading(true);

    try {
      const result = await uploadMasterTimetable(selectedFile);
      setUploadSuccess(
        result.message || `Imported ${result.imported_count} slots.`
      );
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      await loadMasterTimetable();
    } catch (err) {
      setUploadError(err.message || "Failed to import CSV.");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleAddHoliday(event) {
    event.preventDefault();
    setHolidayError("");
    setHolidaySuccess("");
    setIsSavingHoliday(true);

    try {
      await saveHoliday(holidayDate, holidayDesc.trim());
      setHolidaySuccess(`Saved holiday for ${holidayDate}.`);
      setHolidayDate("");
      setHolidayDesc("");
      await loadHolidays();
    } catch (err) {
      setHolidayError(err.message || "Failed to save holiday.");
    } finally {
      setIsSavingHoliday(false);
    }
  }

  async function handleDeleteHoliday(dateStr) {
    setHolidayError("");
    setHolidaySuccess("");
    try {
      await deleteHoliday(dateStr);
      setHolidaySuccess(`Removed holiday on ${dateStr}.`);
      await loadHolidays();
    } catch (err) {
      setHolidayError(err.message || "Failed to delete holiday.");
    }
  }

  return (
    <div className="page-stack">
      <div className="two-col-grid">
        {/* CSV Timetable Import */}
        <section className="card">
          <div className="card-header">
            <div>
              <h1 className="card-title">Master Timetable CSV Import</h1>
              <p className="card-subtitle">
                Upload a CSV to validate and replace all master timetable slots.
              </p>
            </div>
          </div>

          <form className="form-stack" onSubmit={handleCsvUpload}>
            {uploadError && (
              <div className="alert-error" role="alert">
                {uploadError}
              </div>
            )}
            {uploadSuccess && (
              <div className="alert-success" role="status">
                {uploadSuccess}
              </div>
            )}

            <div className="form-field">
              <label className="form-label" htmlFor="timetable-csv-input">
                Timetable CSV File
              </label>
              <input
                ref={fileInputRef}
                id="timetable-csv-input"
                type="file"
                accept=".csv,text/csv"
                className="form-input"
                onChange={(e) => {
                  setSelectedFile(e.target.files?.[0] || null);
                  setUploadError("");
                  setUploadSuccess("");
                }}
              />
              <span className="muted-text">
                Columns: teacher_email, day_of_week (1-5), period_number (1-6),
                grade, section, subject, is_instructional (1 or 0)
              </span>
            </div>

            <div className="button-row">
              <button
                type="submit"
                className="btn btn-primary"
                disabled={isUploading}
              >
                {isUploading ? "Importing..." : "Upload & Import CSV"}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleDownloadSample}
                disabled={isUploading}
              >
                Download Sample CSV
              </button>
            </div>
          </form>
        </section>

        {/* Holiday Manager */}
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Holiday &amp; No-School Dates</h2>
              <p className="card-subtitle">
                Declared holidays block leave intake and show as non-school days.
              </p>
            </div>
          </div>

          <form className="form-stack" onSubmit={handleAddHoliday}>
            {holidayError && (
              <div className="alert-error" role="alert">
                {holidayError}
              </div>
            )}
            {holidaySuccess && (
              <div className="alert-success" role="status">
                {holidaySuccess}
              </div>
            )}

            <div className="inline-form-row">
              <div className="form-field">
                <label className="form-label" htmlFor="holiday-date-input">
                  Holiday Date
                </label>
                <input
                  id="holiday-date-input"
                  type="date"
                  className="form-input"
                  value={holidayDate}
                  onChange={(e) => setHolidayDate(e.target.value)}
                  required
                />
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="holiday-desc-input">
                  Description
                </label>
                <input
                  id="holiday-desc-input"
                  type="text"
                  className="form-input"
                  value={holidayDesc}
                  onChange={(e) => setHolidayDesc(e.target.value)}
                  placeholder="e.g., Founder's Day"
                  maxLength={100}
                />
              </div>

              <button
                type="submit"
                className="btn btn-primary"
                disabled={isSavingHoliday}
              >
                {isSavingHoliday ? "Saving..." : "Add Holiday"}
              </button>
            </div>
          </form>

          <div style={{ marginTop: "1.25rem" }}>
            {isLoadingHolidays ? (
              <p className="muted-text">Loading holidays...</p>
            ) : holidays.length === 0 ? (
              <div className="empty-state">No holidays declared yet.</div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Description</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {holidays.map((holiday) => (
                      <tr key={holiday.holiday_date}>
                        <td>{holiday.holiday_date}</td>
                        <td>{holiday.description || "Declared Holiday"}</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-danger-outline"
                            onClick={() =>
                              handleDeleteHoliday(holiday.holiday_date)
                            }
                          >
                            Delete
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      </div>

      {/* Master Timetable Preview */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Master Timetable Preview</h2>
            <p className="card-subtitle">
              Currently stored baseline schedule ({slots.length} slots)
            </p>
          </div>
        </div>

        {slotsError && (
          <div className="alert-error" role="alert">
            {slotsError}
          </div>
        )}

        {isLoadingSlots ? (
          <p className="muted-text">Loading master timetable...</p>
        ) : slots.length === 0 ? (
          <div className="empty-state">
            No master timetable slots found. Upload a CSV above to get started.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Day</th>
                  <th>Period</th>
                  <th>Teacher</th>
                  <th>Class / Section</th>
                  <th>Subject</th>
                  <th>Type</th>
                </tr>
              </thead>
              <tbody>
                {slots.map((slot) => (
                  <tr key={slot.id}>
                    <td>{DAY_NAMES[slot.day_of_week] || slot.day_of_week}</td>
                    <td>Period {slot.period_number}</td>
                    <td>
                      {slot.teacher_name}{" "}
                      <span className="muted-text">({slot.teacher_email})</span>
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
    </div>
  );
}
