import { useEffect, useRef, useState } from "react";
import {
  deleteHoliday,
  deleteWorkingSaturday,
  getHolidays,
  getMasterTimetable,
  getTimetableOptions,
  getWeeklyTimetable,
  getWorkingSaturdays,
  importMasterTimetableText,
  saveHoliday,
  saveWorkingSaturday,
  uploadMasterTimetable,
} from "../api";
import {
  getMondayOfCurrentWeek,
  getPeriodInfo,
  toLocalIsoDate,
} from "../constants/schedule";
import WeeklyTimetableGrid from "./WeeklyTimetableGrid";

function shiftIsoDate(isoDate, deltaDays) {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  dt.setDate(dt.getDate() + deltaDays);
  return toLocalIsoDate(dt);
}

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

export default function TimetableSetupPage({ user }) {
  const isSuperAdmin = Boolean(user?.is_super_admin);
  const fileInputRef = useRef(null);

  const [selectedFile, setSelectedFile] = useState(null);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState("");
  const [uploadError, setUploadError] = useState("");

  const [slots, setSlots] = useState([]);
  const [isLoadingSlots, setIsLoadingSlots] = useState(true);
  const [slotsError, setSlotsError] = useState("");
  const [showPreview, setShowPreview] = useState(false);

  const [holidays, setHolidays] = useState([]);
  const [isLoadingHolidays, setIsLoadingHolidays] = useState(true);
  const [holidayDate, setHolidayDate] = useState("");
  const [holidayDesc, setHolidayDesc] = useState("");
  const [holidayError, setHolidayError] = useState("");
  const [holidaySuccess, setHolidaySuccess] = useState("");
  const [isSavingHoliday, setIsSavingHoliday] = useState(false);

  // Smart Paste (TSV/CSV) state
  const [pasteText, setPasteText] = useState("");
  const [isPasting, setIsPasting] = useState(false);

  // Working Saturdays state
  const [workingSaturdays, setWorkingSaturdays] = useState([]);
  const [isLoadingSaturdays, setIsLoadingSaturdays] = useState(true);
  const [satDate, setSatDate] = useState("");
  const [satDayOfWeek, setSatDayOfWeek] = useState("1");
  const [satMode, setSatMode] = useState("REGULAR");
  const [satNote, setSatNote] = useState("");
  const [satError, setSatError] = useState("");
  const [satSuccess, setSatSuccess] = useState("");
  const [isSavingSat, setIsSavingSat] = useState(false);

  // Interactive Master Timetable Grid state
  const [gridDate, setGridDate] = useState(getMondayOfCurrentWeek);
  const [filterMode, setFilterMode] = useState("teacher"); // "teacher" | "class"
  const [options, setOptions] = useState({
    grades: [],
    sections: [],
    subjects: [],
    teachers: [],
  });
  const [selectedTeacherId, setSelectedTeacherId] = useState("");
  const [selectedGrade, setSelectedGrade] = useState("");
  const [selectedSection, setSelectedSection] = useState("");
  const [weeklyData, setWeeklyData] = useState(null);
  const [isLoadingWeekly, setIsLoadingWeekly] = useState(true);
  const [weeklyError, setWeeklyError] = useState("");

  async function loadOptions() {
    try {
      const data = await getTimetableOptions();
      setOptions(data);
      if (data.teachers?.length && !selectedTeacherId) {
        setSelectedTeacherId(String(data.teachers[0].id));
      }
      if (data.grades?.length && !selectedGrade) {
        setSelectedGrade(data.grades[0]);
      }
      if (data.sections?.length && !selectedSection) {
        setSelectedSection(data.sections[0]);
      }
    } catch {
      // Non-fatal; grid error banner handles fetch failures
    }
  }

  async function loadWeeklyGrid() {
    if (filterMode === "teacher" && !selectedTeacherId) {
      setIsLoadingWeekly(false);
      return;
    }
    if (filterMode === "class" && (!selectedGrade || !selectedSection)) {
      setIsLoadingWeekly(false);
      return;
    }

    setIsLoadingWeekly(true);
    setWeeklyError("");
    try {
      const params =
        filterMode === "teacher"
          ? { date: gridDate, teacherId: selectedTeacherId }
          : { date: gridDate, grade: selectedGrade, section: selectedSection };
      const data = await getWeeklyTimetable(params);
      setWeeklyData(data);
    } catch (err) {
      setWeeklyError(err.message || "Failed to load weekly timetable grid.");
      setWeeklyData(null);
    } finally {
      setIsLoadingWeekly(false);
    }
  }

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

  async function loadWorkingSaturdays() {
    setIsLoadingSaturdays(true);
    setSatError("");
    try {
      const data = await getWorkingSaturdays();
      setWorkingSaturdays(data);
    } catch (err) {
      setSatError(err.message || "Failed to load working Saturdays.");
    } finally {
      setIsLoadingSaturdays(false);
    }
  }

  useEffect(() => {
    loadMasterTimetable();
    loadHolidays();
    loadWorkingSaturdays();
    loadOptions();
  }, []);

  useEffect(() => {
    loadWeeklyGrid();
  }, [gridDate, filterMode, selectedTeacherId, selectedGrade, selectedSection]);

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
      await loadOptions();
      await loadWeeklyGrid();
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
      await loadWeeklyGrid();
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
      await loadWeeklyGrid();
    } catch (err) {
      setHolidayError(err.message || "Failed to delete holiday.");
    }
  }

  return (
    <div className="page-stack">
      {!isSuperAdmin && (
        <div className="alert-warning" role="status">
          Read-only: Super Admin access required to modify calendar or master
          timetable.
        </div>
      )}

      {/* 1. Declared Holidays */}
      <section className="card">
        <div className="card-header">
          <div>
            <h1 className="card-title">Declared Holidays &amp; No-School Dates</h1>
            <p className="card-subtitle">
              Declared holidays block leave intake and show as non-school days.
            </p>
          </div>
        </div>

        {isSuperAdmin && (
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
        )}

        <div style={{ marginTop: isSuperAdmin ? "1.25rem" : 0 }}>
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
                    {isSuperAdmin && <th>Action</th>}
                  </tr>
                </thead>
                <tbody>
                  {holidays.map((holiday) => (
                    <tr key={holiday.holiday_date}>
                      <td>{holiday.holiday_date}</td>
                      <td>{holiday.description || "Declared Holiday"}</td>
                      {isSuperAdmin && (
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
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      {/* 2. Working Saturdays Manager */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Working Saturdays</h2>
            <p className="card-subtitle">
              Configure Working Saturdays as Regular (all faculty, P1–P11) or
              Special CEP-Only (CEP faculty &amp; sections only, ends 03:10 PM).
            </p>
          </div>
        </div>

        {isSuperAdmin && (
          <form
            className="form-stack"
            onSubmit={async (event) => {
              event.preventDefault();
              setSatError("");
              setSatSuccess("");
              setIsSavingSat(true);
              try {
                await saveWorkingSaturday({
                  satDate,
                  dayOfWeek: satDayOfWeek,
                  mode: satMode,
                  note: satNote.trim(),
                });
                setSatSuccess(`Configured Working Saturday on ${satDate}.`);
                setSatDate("");
                setSatNote("");
                await loadWorkingSaturdays();
                await loadWeeklyGrid();
              } catch (err) {
                setSatError(err.message || "Failed to save Working Saturday.");
              } finally {
                setIsSavingSat(false);
              }
            }}
          >
            {satError && (
              <div className="alert-error" role="alert">
                {satError}
              </div>
            )}
            {satSuccess && (
              <div className="alert-success" role="status">
                {satSuccess}
              </div>
            )}

            <div className="inline-form-row">
              <div className="form-field">
                <label className="form-label" htmlFor="ws-date-input">
                  Saturday Date
                </label>
                <input
                  id="ws-date-input"
                  type="date"
                  className="form-input"
                  value={satDate}
                  onChange={(e) => setSatDate(e.target.value)}
                  required
                />
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="ws-dow-select">
                  Follows Weekday
                </label>
                <select
                  id="ws-dow-select"
                  className="form-input"
                  value={satDayOfWeek}
                  onChange={(e) => setSatDayOfWeek(e.target.value)}
                >
                  <option value="1">Monday</option>
                  <option value="2">Tuesday</option>
                  <option value="3">Wednesday</option>
                  <option value="4">Thursday</option>
                  <option value="5">Friday</option>
                </select>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="ws-mode-select">
                  Type
                </label>
                <select
                  id="ws-mode-select"
                  className="form-input"
                  value={satMode}
                  onChange={(e) => setSatMode(e.target.value)}
                >
                  <option value="REGULAR">Regular Working Saturday</option>
                  <option value="CEP_ONLY">
                    Special CEP-Only Saturday — CEP Faculty &amp; Sections Only,
                    ends 3:10 PM
                  </option>
                </select>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="ws-note-input">
                  Note (Optional)
                </label>
                <input
                  id="ws-note-input"
                  type="text"
                  className="form-input"
                  value={satNote}
                  onChange={(e) => setSatNote(e.target.value)}
                  placeholder="e.g., Extra CEP revision day"
                  maxLength={120}
                />
              </div>

              <button
                type="submit"
                className="btn btn-primary"
                disabled={isSavingSat}
              >
                {isSavingSat ? "Saving..." : "Add Working Saturday"}
              </button>
            </div>
          </form>
        )}

        <div style={{ marginTop: isSuperAdmin ? "1.25rem" : 0 }}>
          {isLoadingSaturdays ? (
            <p className="muted-text">Loading working Saturdays...</p>
          ) : workingSaturdays.length === 0 ? (
            <div className="empty-state">
              No Working Saturdays configured yet.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Saturday Date</th>
                    <th>Follows Weekday</th>
                    <th>Mode</th>
                    <th>Note</th>
                    {isSuperAdmin && <th>Action</th>}
                  </tr>
                </thead>
                <tbody>
                  {workingSaturdays.map((ws) => (
                    <tr key={ws.id}>
                      <td>
                        <strong>{ws.sat_date}</strong>
                      </td>
                      <td>{DAY_NAMES[ws.day_of_week] || ws.day_of_week}</td>
                      <td>
                        <span
                          className={`badge ${
                            ws.mode === "CEP_ONLY"
                              ? "badge-cep"
                              : "badge-instructional"
                          }`}
                        >
                          {ws.mode === "CEP_ONLY"
                            ? "CEP-Only (Ends 3:10 PM)"
                            : "Regular"}
                        </span>
                      </td>
                      <td>{ws.note || "—"}</td>
                      {isSuperAdmin && (
                        <td>
                          <button
                            type="button"
                            className="btn btn-danger-outline"
                            onClick={async () => {
                              setSatError("");
                              setSatSuccess("");
                              try {
                                await deleteWorkingSaturday(ws.id);
                                setSatSuccess(
                                  `Removed Working Saturday ${ws.sat_date}.`
                                );
                                await loadWorkingSaturdays();
                                await loadWeeklyGrid();
                              } catch (err) {
                                setSatError(
                                  err.message ||
                                    "Failed to delete Working Saturday."
                                );
                              }
                            }}
                          >
                            Delete
                          </button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      {/* Interactive Master Timetable Grid */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Interactive Master Timetable Grid</h2>
            <p className="card-subtitle">
              Inspect weekly schedules by teacher or class with live holiday,
              leave, and substitution overlays.
            </p>
          </div>

          <div className="filter-tabs" role="tablist" aria-label="Grid filter mode">
            <button
              type="button"
              role="tab"
              aria-selected={filterMode === "teacher"}
              className={`nav-tab ${filterMode === "teacher" ? "active" : ""}`}
              onClick={() => setFilterMode("teacher")}
            >
              View by Teacher
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={filterMode === "class"}
              className={`nav-tab ${filterMode === "class" ? "active" : ""}`}
              onClick={() => setFilterMode("class")}
            >
              View by Class
            </button>
          </div>
        </div>

        <div className="inline-form-row" style={{ marginBottom: "1.25rem" }}>
          <div className="form-field" style={{ maxWidth: "200px" }}>
            <label className="form-label" htmlFor="admin-grid-date">
              Week Date
            </label>
            <input
              id="admin-grid-date"
              type="date"
              className="form-input"
              value={gridDate}
              onChange={(e) => setGridDate(e.target.value)}
            />
          </div>

          {filterMode === "teacher" ? (
            <div className="form-field">
              <label className="form-label" htmlFor="admin-grid-teacher">
                Teacher
              </label>
              <select
                id="admin-grid-teacher"
                className="form-input"
                value={selectedTeacherId}
                onChange={(e) => setSelectedTeacherId(e.target.value)}
              >
                {options.teachers.length === 0 ? (
                  <option value="">No teachers found</option>
                ) : (
                  options.teachers.map((t) => (
                    <option key={t.id} value={String(t.id)}>
                      {t.full_name} ({t.email})
                    </option>
                  ))
                )}
              </select>
            </div>
          ) : (
            <>
              <div className="form-field">
                <label className="form-label" htmlFor="admin-grid-grade">
                  Grade
                </label>
                <select
                  id="admin-grid-grade"
                  className="form-input"
                  value={selectedGrade}
                  onChange={(e) => setSelectedGrade(e.target.value)}
                >
                  {options.grades.length === 0 ? (
                    <option value="">No grades</option>
                  ) : (
                    options.grades.map((g) => (
                      <option key={g} value={g}>
                        {g}
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="admin-grid-section">
                  Section
                </label>
                <select
                  id="admin-grid-section"
                  className="form-input"
                  value={selectedSection}
                  onChange={(e) => setSelectedSection(e.target.value)}
                >
                  {options.sections.length === 0 ? (
                    <option value="">No sections</option>
                  ) : (
                    options.sections.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))
                  )}
                </select>
              </div>
            </>
          )}
        </div>

        <WeeklyTimetableGrid
          weeklyData={weeklyData}
          isLoading={isLoadingWeekly}
          error={weeklyError}
          onPrevWeek={() => setGridDate((d) => shiftIsoDate(d, -7))}
          onThisWeek={() => setGridDate(getMondayOfCurrentWeek())}
          onNextWeek={() => setGridDate((d) => shiftIsoDate(d, 7))}
        />
      </section>

      {/* 3. Master Timetable CSV Import / Smart Paste */}
      {isSuperAdmin ? (
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Master Timetable CSV Import</h2>
              <p className="card-subtitle">
                Upload a CSV or paste Excel rows to validate and replace all
                master timetable slots.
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
                Columns: teacher_email, day_of_week (1-5), period_number (1-11),
                grade, section, subject, is_instructional (1 or 0)
              </span>
            </div>

            <div className="button-row">
              <button
                type="submit"
                className="btn btn-primary"
                disabled={isUploading || isPasting}
              >
                {isUploading ? "Importing..." : "Upload & Import CSV"}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleDownloadSample}
                disabled={isUploading || isPasting}
              >
                Download Sample CSV
              </button>
            </div>
          </form>

          <div
            style={{
              marginTop: "1.25rem",
              paddingTop: "1rem",
              borderTop: "1px solid var(--border)",
            }}
          >
            <div className="form-field">
              <label className="form-label" htmlFor="timetable-paste-input">
                Smart Paste (TSV / CSV from Excel)
              </label>
              <textarea
                id="timetable-paste-input"
                className="form-input"
                rows={4}
                value={pasteText}
                onChange={(e) => {
                  setPasteText(e.target.value);
                  setUploadError("");
                  setUploadSuccess("");
                }}
                placeholder="Paste tab-separated or comma-separated rows with header row..."
              />
            </div>
            <div style={{ marginTop: "0.65rem" }}>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={isPasting || isUploading || !pasteText.trim()}
                onClick={async () => {
                  setUploadError("");
                  setUploadSuccess("");
                  setIsPasting(true);
                  try {
                    const res = await importMasterTimetableText(pasteText);
                    setUploadSuccess(
                      res.message || `Imported ${res.imported_count} slots.`
                    );
                    setPasteText("");
                    await loadMasterTimetable();
                    await loadOptions();
                    await loadWeeklyGrid();
                  } catch (err) {
                    setUploadError(
                      err.message || "Failed to import pasted timetable data."
                    );
                  } finally {
                    setIsPasting(false);
                  }
                }}
              >
                {isPasting ? "Importing..." : "Import Pasted Data"}
              </button>
            </div>
          </div>
        </section>
      ) : (
        <section className="card">
          <div className="card-header" style={{ marginBottom: 0 }}>
            <div>
              <h2 className="card-title">Master Timetable CSV Import</h2>
              <p className="card-subtitle">
                Read-only: Super Admin access required to modify calendar or
                master timetable.
              </p>
            </div>
          </div>
        </section>
      )}

      {/* Master Timetable Preview (Collapsed by Default) */}
      <section className="card">
        <div className="card-header" style={{ marginBottom: showPreview ? "1rem" : 0 }}>
          <div>
            <h2 className="card-title">Master Timetable Preview</h2>
            <p className="card-subtitle">
              Currently stored baseline schedule ({slots.length} slots)
            </p>
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            aria-expanded={showPreview}
            onClick={() => setShowPreview((prev) => !prev)}
          >
            {showPreview ? "Hide Preview" : "Show Preview"}
          </button>
        </div>

        {showPreview && (
          <>
            {slotsError && (
              <div className="alert-error" role="alert">
                {slotsError}
              </div>
            )}

            {isLoadingSlots ? (
              <p className="muted-text">Loading master timetable...</p>
            ) : slots.length === 0 ? (
              <div className="empty-state">
                No master timetable slots found. Upload a CSV above to get
                started.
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
                    {slots.map((slot) => {
                      const pInfo = getPeriodInfo(slot.period_number);
                      return (
                        <tr key={slot.id}>
                          <td>
                            {DAY_NAMES[slot.day_of_week] || slot.day_of_week}
                          </td>
                          <td>
                            <strong>Period {slot.period_number}</strong>{" "}
                            {(pInfo.isCep || slot.is_cep === 1) && (
                              <span className="badge badge-cep">CEP</span>
                            )}
                            <span className="period-time-sub">
                              {pInfo.time}
                            </span>
                          </td>
                          <td>
                            {slot.teacher_name}{" "}
                            <span className="muted-text">
                              ({slot.teacher_email})
                            </span>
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
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
