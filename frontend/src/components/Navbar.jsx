import { useEffect, useState } from "react";
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../api";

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

export default function Navbar({ user, activeTab, onSelectTab, onLogout }) {
  const isAdmin = user.role === "ADMIN";
  const tabs = isAdmin ? ADMIN_TABS : TEACHER_TABS;
  const displayName = user.full_name || user.name || user.email;

  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOpen, setIsOpen] = useState(false);

  async function loadNotifications() {
    try {
      const data = await getNotifications();
      setNotifications(data.notifications || []);
      setUnreadCount(data.unread_count || 0);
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
          <div className="notif-wrapper">
            <button
              type="button"
              className="bell-button bell-button-interactive"
              aria-label={`Notifications (${unreadCount} unread)`}
              aria-expanded={isOpen}
              onClick={handleToggleBell}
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
              {unreadCount > 0 && (
                <span className="bell-badge">{unreadCount}</span>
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
                  {unreadCount > 0 && (
                    <button
                      type="button"
                      className="btn-link"
                      onClick={handleMarkAllRead}
                    >
                      Mark all read
                    </button>
                  )}
                </div>

                {notifications.length === 0 ? (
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
                    {notifications.map((n) => (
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
