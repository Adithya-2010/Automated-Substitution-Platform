export const TEACHER_TABS = [
  { id: "timetable", label: "My Timetable" },
  { id: "request-leave", label: "Request Leave" },
  { id: "class-request", label: "Class Request" },
];

export const ADMIN_TABS = [
  { id: "substitution-board", label: "Substitution Board" },
  { id: "leave-approvals", label: "Leave Approvals" },
  { id: "timetable-holidays", label: "Timetable & Holidays" },
  { id: "engine-settings", label: "Engine Settings" },
  { id: "analytics", label: "Analytics" },
];

export default function Navbar({ user, activeTab, onSelectTab, onLogout }) {
  const isAdmin = user.role === "ADMIN";
  const tabs = isAdmin ? ADMIN_TABS : TEACHER_TABS;
  const displayName = user.full_name || user.name || user.email;

  return (
    <header className="navbar">
      <div className="navbar-inner">
        <div className="navbar-brand">
          <span className="navbar-brand-mark" aria-hidden="true">
            AS
          </span>
          <span>Automated Substitution Platform</span>
        </div>

        <nav className="navbar-tabs" aria-label="Primary navigation">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={`nav-tab ${activeTab === tab.id ? "active" : ""}`}
              aria-current={activeTab === tab.id ? "page" : undefined}
              onClick={() => onSelectTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="navbar-user">
          {!isAdmin && (
            <button
              type="button"
              className="bell-button"
              aria-label="Notifications (0 unread)"
              title="Notifications (coming in Sprint 4)"
            >
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
                <path d="M13.73 21a2 2 0 0 1-3.46 0" />
              </svg>
              <span className="bell-badge">0</span>
            </button>
          )}

          <div className="user-meta">
            <span className="user-name">{displayName}</span>
            <span
              className={`badge ${isAdmin ? "badge-admin" : "badge-teacher"}`}
            >
              {user.role}
            </span>
          </div>

          <button type="button" className="btn btn-secondary" onClick={onLogout}>
            Logout
          </button>
        </div>
      </div>
    </header>
  );
}
