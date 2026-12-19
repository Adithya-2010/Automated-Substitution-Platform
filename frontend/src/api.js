const API_BASE_URL = "http://localhost:8000";
const TOKEN_STORAGE_KEY = "asp_access_token";

let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

export function getToken() {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  }
}

export function clearToken() {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export async function apiRequest(path, options = {}) {
  const token = getToken();
  const headers = new Headers(options.headers || {});

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const isFormData =
    typeof FormData !== "undefined" && options.body instanceof FormData;
  if (options.body && !isFormData && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  } else {
    const text = await response.text();
    data = text ? { detail: text } : null;
  }

  if (response.status === 401) {
    clearToken();
    if (unauthorizedHandler) {
      unauthorizedHandler();
    }
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    if (data && typeof data.detail === "string" && data.detail.trim()) {
      message = data.detail;
    } else if (data && Array.isArray(data.detail) && data.detail.length > 0) {
      message = data.detail
        .map((item) => {
          if (typeof item === "string") return item;
          const field = Array.isArray(item.loc)
            ? item.loc.filter((p) => p !== "body").join(".")
            : "";
          return field ? `${field}: ${item.msg}` : item.msg;
        })
        .filter(Boolean)
        .join("; ");
    }
    const error = new Error(message);
    error.status = response.status;
    error.data = data;
    throw error;
  }

  return data;
}

export async function login(email, password) {
  const data = await apiRequest("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  setToken(data.access_token);
  return data;
}

export async function getCurrentUser() {
  return apiRequest("/api/auth/me", { method: "GET" });
}

export async function uploadMasterTimetable(file) {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest("/api/timetable/import", {
    method: "POST",
    body: formData,
  });
}

export async function importMasterTimetableText(rawText) {
  return apiRequest("/api/timetable/import-paste", {
    method: "POST",
    body: JSON.stringify({ raw_text: rawText }),
  });
}

export async function getMasterTimetable() {
  return apiRequest("/api/timetable/master", { method: "GET" });
}

export async function getHolidays() {
  return apiRequest("/api/holidays", { method: "GET" });
}

export async function saveHoliday(holidayDate, description) {
  return apiRequest("/api/holidays", {
    method: "POST",
    body: JSON.stringify({ holiday_date: holidayDate, description }),
  });
}

export async function deleteHoliday(holidayDate) {
  return apiRequest(`/api/holidays/${encodeURIComponent(holidayDate)}`, {
    method: "DELETE",
  });
}

export async function getWorkingSaturdays() {
  return apiRequest("/api/working-saturdays", { method: "GET" });
}

export async function saveWorkingSaturday({ satDate, dayOfWeek, mode, note }) {
  return apiRequest("/api/working-saturdays", {
    method: "POST",
    body: JSON.stringify({
      sat_date: satDate,
      day_of_week: Number(dayOfWeek),
      mode,
      note: note || null,
    }),
  });
}

export async function deleteWorkingSaturday(id) {
  return apiRequest(`/api/working-saturdays/${id}`, {
    method: "DELETE",
  });
}

export async function getDailyTimetable(dateStr) {
  const query = dateStr ? `?date=${encodeURIComponent(dateStr)}` : "";
  return apiRequest(`/api/timetable/daily${query}`, { method: "GET" });
}

export async function getTimetableOptions() {
  return apiRequest("/api/timetable/options", { method: "GET" });
}

export async function getWeeklyTimetable({
  date,
  teacherId,
  grade,
  section,
} = {}) {
  const params = new URLSearchParams();
  if (date) params.set("date", date);
  if (teacherId) params.set("teacher_id", String(teacherId));
  if (grade) params.set("grade", grade);
  if (section) params.set("section", section);
  const qs = params.toString();
  return apiRequest(`/api/timetable/weekly${qs ? `?${qs}` : ""}`, {
    method: "GET",
  });
}

export async function getProposedSubOptions(
  leaveDate,
  startPeriod = 1,
  endPeriod = 11
) {
  const params = new URLSearchParams({
    date: leaveDate,
    start_period: String(startPeriod),
    end_period: String(endPeriod),
  });
  return apiRequest(`/api/leaves/proposed-sub-options?${params.toString()}`, {
    method: "GET",
  });
}

export async function createLeaveRequest(
  leaveDate,
  leaveType,
  reason,
  startPeriod = null,
  endPeriod = null,
  proposedSubs = []
) {
  return apiRequest("/api/leaves", {
    method: "POST",
    body: JSON.stringify({
      leave_date: leaveDate,
      leave_type: leaveType,
      start_period: startPeriod ? Number(startPeriod) : null,
      end_period: endPeriod ? Number(endPeriod) : null,
      reason: reason || null,
      proposed_subs: proposedSubs.length > 0 ? proposedSubs : null,
    }),
  });
}

export async function createUnplannedLeave(
  leaveDate,
  leaveType,
  reason,
  startPeriod = null,
  endPeriod = null
) {
  return apiRequest("/api/leaves/unplanned", {
    method: "POST",
    body: JSON.stringify({
      leave_date: leaveDate,
      leave_type: leaveType,
      start_period: startPeriod ? Number(startPeriod) : null,
      end_period: endPeriod ? Number(endPeriod) : null,
      reason: reason || null,
    }),
  });
}

export async function getMyLeaves() {
  return apiRequest("/api/leaves/my", { method: "GET" });
}

export async function getAllLeaves(statusFilter = "PENDING") {
  const query = statusFilter
    ? `?status=${encodeURIComponent(statusFilter)}`
    : "";
  return apiRequest(`/api/leaves${query}`, { method: "GET" });
}

export async function reviewLeaveRequest(leaveId, status, adminRemarks) {
  return apiRequest(`/api/leaves/${leaveId}/review`, {
    method: "PATCH",
    body: JSON.stringify({
      status,
      admin_remarks: adminRemarks || null,
    }),
  });
}

export async function acknowledgeUnplannedLeave(leaveId) {
  return apiRequest(`/api/leaves/${leaveId}/ack`, {
    method: "PATCH",
  });
}

export async function createClassRequest(payload) {
  return apiRequest("/api/class-requests", {
    method: "POST",
    body: JSON.stringify({
      grade: payload.grade,
      section: payload.section,
      subject: payload.subject,
      reason: payload.reason || null,
    }),
  });
}

export async function getMyClassRequests() {
  return apiRequest("/api/class-requests/my", { method: "GET" });
}

export async function getAllClassRequests(statusFilter = "OPEN") {
  const query = statusFilter
    ? `?status=${encodeURIComponent(statusFilter)}`
    : "";
  return apiRequest(`/api/class-requests${query}`, { method: "GET" });
}

export async function closeClassRequest(requestId) {
  return apiRequest(`/api/class-requests/${requestId}/close`, {
    method: "PATCH",
  });
}

export async function getEngineSettings() {
  return apiRequest("/api/engine-settings", { method: "GET" });
}

export async function updateEngineSettings(settings) {
  return apiRequest("/api/engine-settings", {
    method: "PUT",
    body: JSON.stringify({
      w_exact_class: Number(settings.w_exact_class),
      w_same_grade: Number(settings.w_same_grade),
      w_weekly_penalty: Number(settings.w_weekly_penalty),
      max_consecutive_periods: Number(settings.max_consecutive_periods),
      max_weekly_subs: Number(settings.max_weekly_subs),
    }),
  });
}

export async function getSubstitutions(dateStr) {
  const query = dateStr ? `?date=${encodeURIComponent(dateStr)}` : "";
  return apiRequest(`/api/substitutions${query}`, { method: "GET" });
}

export async function getSubstitutionMatrix(dateStr) {
  const query = dateStr ? `?date=${encodeURIComponent(dateStr)}` : "";
  return apiRequest(`/api/substitutions/matrix${query}`, { method: "GET" });
}

export async function generateSubstitutions(dateStr) {
  return apiRequest("/api/substitutions/generate", {
    method: "POST",
    body: JSON.stringify({ date: dateStr }),
  });
}

export async function publishSubstitutions(dateStr) {
  return apiRequest("/api/substitutions/publish", {
    method: "POST",
    body: JSON.stringify({ date: dateStr }),
  });
}

export async function getSubstitutionCandidates(subId) {
  return apiRequest(`/api/substitutions/${subId}/candidates`, {
    method: "GET",
  });
}

export async function assignSubstitution(
  subId,
  substituteTeacherId,
  reason = null
) {
  return apiRequest(`/api/substitutions/${subId}/assign`, {
    method: "PATCH",
    body: JSON.stringify({
      substitute_teacher_id: substituteTeacherId,
      reason: reason || null,
    }),
  });
}

export async function getNotifications() {
  return apiRequest("/api/notifications", { method: "GET" });
}

export async function markNotificationRead(notifId) {
  return apiRequest(`/api/notifications/${notifId}/read`, {
    method: "PATCH",
  });
}

export async function markAllNotificationsRead() {
  return apiRequest("/api/notifications/read-all", {
    method: "PATCH",
  });
}

export async function getMySubstitutions() {
  return apiRequest("/api/substitutions/my", { method: "GET" });
}

export async function acknowledgeSubstitution(subId) {
  return apiRequest(`/api/substitutions/${subId}/acknowledge`, {
    method: "PATCH",
  });
}

export async function getAnalyticsSummary({ startDate, endDate } = {}) {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return apiRequest(`/api/analytics/summary${qs ? `?${qs}` : ""}`, {
    method: "GET",
  });
}

export async function getMessageUsers() {
  return apiRequest("/api/messages/users", { method: "GET" });
}

export async function getConversations() {
  return apiRequest("/api/messages/conversations", { method: "GET" });
}

export async function getMessageThread(otherUserId) {
  return apiRequest(`/api/messages/${otherUserId}`, { method: "GET" });
}

export async function sendDirectMessage(recipientId, body) {
  return apiRequest("/api/messages", {
    method: "POST",
    body: JSON.stringify({
      recipient_id: Number(recipientId),
      body,
    }),
  });
}
