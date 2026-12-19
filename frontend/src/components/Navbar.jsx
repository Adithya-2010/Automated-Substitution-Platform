import { useEffect, useState } from "react";
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../api";

export const TEACHER_TABS = [
  { id: "timetable", label: "My Timetable", shortLabel: "Timetable", icon: "calendar" },
  { id: "request-leave", label: "Request Leave", shortLabel: "Leave", icon: "leave" },
  { id: "class-request", label: "Class Requests", shortLabel: "Requests", icon: "plus" },
  { id: "messages", label: "Messages", shortLabel: "Messages", icon: "message" },
];

export const ADMIN_TABS = [
  { id: "substitution-board", label: "Substitution Board", shortLabel: "Board", icon: "board" },
  { id: "leave-approvals", label: "Leave Approvals", shortLabel: "Approvals", icon: "check" },
  { id: "timetable-holidays", label: "Timetable & Holidays", shortLabel: "Calendar", icon: "calendar" },
  { id: "analytics", label: "Analytics", shortLabel: "Analytics", icon: "chart" },
  { id: "engine-settings", label: "Engine Settings", shortLabel: "Settings", icon: "sliders" },
  { id: "messages", label: "Messages", shortLabel: "Messages", icon: "message" },
];

function TabIcon({ name }) {
  const common = {
    width: 18,
    height: 18,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 2,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": true,
  };
  switch (name) {
    case "calendar":
      return (
        <svg {...common}>
          <rect x="3" y="4" width="18" height="18" rx="2" />
          <line x1="16" y1="2" x2="16" y2="6" />
          <line x1="8" y1="2" x2="8" y2="6" />
          <line x1="3" y1="10" x2="21" y2="10" />
        </svg>
      );
    case "leave":
      return (
        <svg {...common}>
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
          <polyline points="14 2 14 8 20 8" />
          <line x1="9" y1="15" x2="15" y2="15" />
        </svg>
      );
    case "plus":
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <line x1="12" y1="8" x2="12" y2="16" />
          <line x1="8" y1="12" x2="16" y2="12" />
        </svg>
      );
    case "board":
      return (
        <svg {...common}>
          <rect x="3" y="3" width="7" height="7" />
          <rect x="14" y="3" width="7" height="7" />
          <rect x="3" y="14" width="7" height="7" />
          <rect x="14" y="14" width="7" height="7" />
        </svg>
      );
    case "check":
      return (
        <svg {...common}>
          <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
          <polyline points="22 4 12 14.01 9 11.01" />
        </svg>
      );
    case "chart":
      return (
        <svg {...common}>
          <line x1="18" y1="20" x2="18" y2="10" />
          <line x1="12" y1="20" x2="12" y2="4" />
          <line x1="6" y1="20" x2="6" y2="14" />
        </svg>
      );
    case "message":
      return (
        <svg {...common}>
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
      );
    default:
      return (
        <svg {...common}>
          <line x1="4" y1="21" x2="4" y2="14" />
          <line x1="4" y1="10" x2="4" y2="3" />
          <line x1="12" y1="21" x2="12" y2="12" />
          <line x1="12" y1="8" x2="12" y2="3" />
          <line x1="20" y1="21" x2="20" y2="16" />
          <line x1="20" y1="12" x2="20" y2="3" />
          <line x1="1" y1="14" x2="7" y2="14" />
          <line x1="9" y1="8" x2="15" y2="8" />
          <line x1="17" y1="16" x2="23" y2="16" />
        </svg>
      );
  }
}

function formatShortTime(isoStr) {
  if (!isoStr) return "";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return isoStr.slice(0, 16);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function Navbar({
  user,
  activeTab,
  onSelectTab,
  onLogout,
  theme,
  onToggleTheme,
}) {
  const isAdmin = user.role === "ADMIN";
  const roleLabel = isAdmin && user.is_super_admin ? "SUPER ADMIN" : user.role;
  const tabs = isAdmin ? ADMIN_TABS : TEACHER_TABS;
  const displayName = user.full_name || user.name || user.email;

  const hiddenStorageKey = `hidden_notifications_${user.id || user.email}`;

  const [notifications, setNotifications] = useState([]);
  const [hiddenIds, setHiddenIds] = useState(() => {
    try {
      const raw = localStorage.getItem(hiddenStorageKey);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  });
  const [isOpen, setIsOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(hiddenStorageKey);
      const parsed = raw ? JSON.parse(raw) : [];
      setHiddenIds(Array.isArray(parsed) ? parsed : []);
    } catch {
      setHiddenIds([]);
    }
  }, [hiddenStorageKey]);

  const visibleNotifications = notifications.filter(
    (n) => !hiddenIds.includes(n.id)
  );
  const visibleUnreadCount = visibleNotifications.filter(
    (n) => n.is_read === 0
  ).length;
  
  const unreadNotifications = visibleNotifications.filter((n) => n.is_read === 0);

  const tabBadgeCounts = unreadNotifications.reduce((counts, n) => {
    const kind = n.notif_type || n.type || "";
    const title = (n.title || "").toLowerCase();

    if (
      kind === "LEAVE_SUBMITTED" ||
      kind === "LEAVE_APPROVED" ||
      kind === "LEAVE_REJECTED" ||
      title.includes("leave request") ||
      title.includes("pending leave") ||
      title.includes("leave approved") ||
      title.includes("leave rejected")
    ) {
      const targetTab = isAdmin ? "leave-approvals" : "request-leave";
      counts[targetTab] = (counts[targetTab] || 0) + 1;
    } else if (kind === "UNPLANNED_LEAVE" || title.includes("unplanned leave")) {
      counts["leave-approvals"] = (counts["leave-approvals"] || 0) + 1;
      counts["substitution-board"] = (counts["substitution-board"] || 0) + 1;
    } else if (kind === "UNCOVERED_SLOT" || title.includes("uncovered")) {
      counts["substitution-board"] = (counts["substitution-board"] || 0) + 1;
    } else if (kind === "SUB_ASSIGNED" || title.includes("substitution duty")) {
      counts["timetable"] = (counts["timetable"] || 0) + 1;
    } else if (kind === "CLASS_REQUEST_OPEN" || title.includes("class request")) {
      counts["class-request"] = (counts["class-request"] || 0) + 1;
    } else if (kind === "DIRECT_MESSAGE" || title.includes("new message")) {
      counts["messages"] = (counts["messages"] || 0) + 1;
    }

    return counts;
  }, {});

  async function loadNotifications() {
    try {
      const data = await getNotifications();
      setNotifications(data.notifications || []);
    } catch {
      // Ignore transient notification fetch errors
    }
  }

  useEffect(() => {
    loadNotifications();
  }, [activeTab]);

  async function handleToggleBell() {
    const nextOpen = !isOpen;
    setIsOpen(nextOpen);
    if (nextOpen) {
      await loadNotifications();
    }
  }

  async function handleMarkRead(notifId) {
    try {
      await markNotificationRead(notifId);
      await loadNotifications();
    } catch {
      // Ignore
    }
  }

  async function handleMarkAllRead() {
    try {
      await markAllNotificationsRead();
      await loadNotifications();
    } catch {
      // Ignore
    }
  }

  function handleClearNotifications() {
    const nextHidden = Array.from(
      new Set([...hiddenIds, ...visibleNotifications.map((n) => n.id)])
    );
    setHiddenIds(nextHidden);
    try {
      localStorage.setItem(hiddenStorageKey, JSON.stringify(nextHidden));
    } catch {
      // Ignore storage quota errors
    }
  }

  function handleSelectTab(tabId) {
    setMobileMenuOpen(false);
    setIsOpen(false);
    onSelectTab(tabId);
  }

  return (
    <>
      <header className="navbar">
        <div className="navbar-inner">
          <div className="navbar-brand">
            <span className="navbar-brand-mark" aria-hidden="true">
              AS
            </span>
            <span className="brand-title-full">
              Automated Substitution Platform
            </span>
            <span className="brand-title-compact">ASOE</span>
          </div>

          <nav className="navbar-tabs" aria-label="Primary navigation">
            {tabs.map((tab) => {
              const count = tabBadgeCounts[tab.id] || 0;
              return (
                <button
                  key={tab.id}
                  type="button"
                  className={`nav-tab ${activeTab === tab.id ? "active" : ""}`}
                  aria-current={activeTab === tab.id ? "page" : undefined}
                  onClick={() => handleSelectTab(tab.id)}
                >
                  <span>{tab.label}</span>
                  {count > 0 && (
                    <span
                      className="nav-tab-badge"
                      aria-label={`${count} unread`}
                    >
                      {count > 99 ? "99+" : count}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          <div className="navbar-user">
            <div className="notif-wrapper">
              <button
                type="button"
                className="bell-button bell-button-interactive"
                aria-label={`Notifications (${visibleUnreadCount} unread)`}
                aria-expanded={isOpen}
                onClick={() => {
                  setMobileMenuOpen(false);
                  handleToggleBell();
                }}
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
                {visibleUnreadCount > 0 && (
                  <span className="bell-badge">{visibleUnreadCount}</span>
                )}
              </button>

              {isOpen && (
                <div
                  className="notif-dropdown"
                  role="region"
                  aria-label="Notifications list"
                >
                  <div className="notif-header">
                    <strong style={{ fontSize: "0.88rem" }}>Notifications</strong>
                    <div className="notif-header-actions">
                      {visibleUnreadCount > 0 && (
                        <button
                          type="button"
                          className="btn-link"
                          onClick={handleMarkAllRead}
                        >
                          Mark all read
                        </button>
                      )}
                      {visibleNotifications.length > 0 && (
                        <button
                          type="button"
                          className="btn-link"
                          onClick={handleClearNotifications}
                        >
                          Clear
                        </button>
                      )}
                    </div>
                  </div>

                  {visibleNotifications.length === 0 ? (
                    <div
                      style={{
                        padding: "1.25rem",
                        textAlign: "center",
                        color: "var(--text-muted)",
                        fontSize: "0.85rem",
                      }}
                    >
                      No notifications
                    </div>
                  ) : (
                    <div className="notif-list">
                      {visibleNotifications.map((n) => (
                        <div
                          key={n.id}
                          className={`notif-item ${
                            n.is_read === 0 ? "notif-item-unread" : ""
                          }`}
                        >
                          <div className="notif-item-title">{n.title}</div>
                          <div className="notif-item-msg">{n.message}</div>
                          <div className="notif-item-footer">
                            <span className="muted-text" style={{ fontSize: "0.72rem" }}>
                              {formatShortTime(n.created_at)}
                            </span>
                            {n.is_read === 0 && (
                              <button
                                type="button"
                                className="btn-link"
                                onClick={() => handleMarkRead(n.id)}
                              >
                                Mark as read
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            <button
              type="button"
              className="btn btn-secondary navbar-action-btn theme-toggle-btn"
              onClick={onToggleTheme}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            >
              <span aria-hidden="true">{theme === "dark" ? "☀" : "🌙"}</span>
              <span className="theme-btn-label">
                {theme === "dark" ? "Light" : "Dark"}
              </span>
            </button>

            <div className="user-meta">
              <span className="user-name">{displayName}</span>
              <span
                className={`badge ${isAdmin ? "badge-admin" : "badge-teacher"}`}
              >
                {roleLabel}
              </span>
            </div>

            <button
              type="button"
              className="btn btn-secondary navbar-action-btn desktop-logout-btn"
              onClick={onLogout}
              aria-label="Logout"
              title="Logout"
            >
              <svg
                className="logout-icon-only"
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                <polyline points="16 17 21 12 16 7" />
                <line x1="21" y1="12" x2="9" y2="12" />
              </svg>
              <span className="logout-btn-label">Logout</span>
            </button>

            <button
              type="button"
              className="bell-button bell-button-interactive mobile-menu-toggle"
              aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
              aria-expanded={mobileMenuOpen}
              onClick={() => {
                setIsOpen(false);
                setMobileMenuOpen((prev) => !prev);
              }}
            >
              {mobileMenuOpen ? "✕" : "☰"}
            </button>
          </div>
        </div>
      </header>

      {mobileMenuOpen && (
        <>
          <div
            className="mobile-drawer-backdrop"
            onClick={() => setMobileMenuOpen(false)}
            aria-hidden="true"
          />
          <div className="mobile-drawer" role="dialog" aria-label="Navigation menu">
            <div className="mobile-drawer-user">
              <div>
                <div className="mobile-drawer-name">{displayName}</div>
                <div className="mobile-drawer-email">{user.email}</div>
              </div>
              <span
                className={`badge ${isAdmin ? "badge-admin" : "badge-teacher"}`}
              >
                {roleLabel}
              </span>
            </div>

            <nav className="mobile-drawer-nav" aria-label="Mobile drawer navigation">
              {tabs.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  className={`mobile-drawer-link ${
                    activeTab === tab.id ? "active" : ""
                  }`}
                  onClick={() => handleSelectTab(tab.id)}
                >
                  <TabIcon name={tab.icon} />
                  <span>{tab.label}</span>
                </button>
              ))}
            </nav>

            <button
              type="button"
              className="btn btn-primary btn-full mobile-drawer-logout"
              onClick={() => {
                setMobileMenuOpen(false);
                onLogout();
              }}
            >
              Logout
            </button>
          </div>
        </>
      )}

      <nav className="mobile-bottom-nav no-print" aria-label="Mobile quick navigation">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            className={`mobile-bottom-tab ${activeTab === tab.id ? "active" : ""}`}
            aria-current={activeTab === tab.id ? "page" : undefined}
            onClick={() => handleSelectTab(tab.id)}
          >
            <TabIcon name={tab.icon} />
            <span>{tab.shortLabel}</span>
          </button>
        ))}
      </nav>
    </>
  );
}
