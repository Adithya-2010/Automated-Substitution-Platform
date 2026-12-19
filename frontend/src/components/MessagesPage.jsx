import { useEffect, useMemo, useRef, useState } from "react";
import {
  getConversations,
  getMessageThread,
  getMessageUsers,
  sendDirectMessage,
} from "../api";

function formatMsgTime(isoStr) {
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

function getRoleBadgeText(role, isSuperAdmin) {
  if (role === "ADMIN") return isSuperAdmin ? "SUPER ADMIN" : "ADMIN";
  return "TEACHER";
}

export default function MessagesPage({ user }) {
  const [users, setUsers] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [search, setSearch] = useState("");
  const [selectedUserId, setSelectedUserId] = useState(null);
  const [mobileThreadOpen, setMobileThreadOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isLoadingThread, setIsLoadingThread] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState("");

  const threadEndRef = useRef(null);

  async function refreshConversations() {
    try {
      const convos = await getConversations();
      setConversations(Array.isArray(convos) ? convos : []);
    } catch {
      // Ignore transient polling errors
    }
  }

  async function refreshThread(otherId, showLoader = false) {
    if (!otherId) return;
    if (showLoader) setIsLoadingThread(true);
    try {
      const thread = await getMessageThread(otherId);
      setMessages(Array.isArray(thread) ? thread : []);
    } catch (err) {
      if (showLoader) {
        setError(err.message || "Failed to load conversation.");
      }
    } finally {
      if (showLoader) setIsLoadingThread(false);
    }
  }

  // Initial load of users + conversations
  useEffect(() => {
    let cancelled = false;
    setIsLoadingList(true);
    setError("");

    Promise.all([getMessageUsers(), getConversations()])
      .then(([userList, convoList]) => {
        if (cancelled) return;
        const safeUsers = Array.isArray(userList) ? userList : [];
        const safeConvos = Array.isArray(convoList) ? convoList : [];
        setUsers(safeUsers);
        setConversations(safeConvos);

        if (safeConvos.length > 0) {
          setSelectedUserId(safeConvos[0].other_user_id);
        } else if (safeUsers.length > 0) {
          setSelectedUserId(safeUsers[0].id);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message || "Failed to load messages.");
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoadingList(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  // Load thread whenever selected user changes
  useEffect(() => {
    if (!selectedUserId) {
      setMessages([]);
      return;
    }
    refreshThread(selectedUserId, true).then(() => refreshConversations());
  }, [selectedUserId]);

  // Poll conversations and active thread every 5 seconds
  useEffect(() => {
    const intervalId = window.setInterval(() => {
      refreshConversations();
      if (selectedUserId) {
        refreshThread(selectedUserId, false);
      }
    }, 5000);

    return () => window.clearInterval(intervalId);
  }, [selectedUserId]);

  // Auto-scroll to latest message
  useEffect(() => {
    threadEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, selectedUserId]);

  const contacts = useMemo(() => {
    const convoMap = new Map();
    for (const c of conversations) {
      convoMap.set(c.other_user_id, c);
    }

    const merged = users.map((u) => {
      const convo = convoMap.get(u.id);
      return {
        id: u.id,
        full_name: u.full_name,
        email: u.email,
        role: u.role,
        is_super_admin: Boolean(u.is_super_admin),
        last_message: convo?.last_message || "",
        last_message_at: convo?.last_message_at || "",
        unread_count: convo?.unread_count || 0,
      };
    });

    merged.sort((a, b) => {
      if (a.last_message_at && b.last_message_at) {
        return b.last_message_at.localeCompare(a.last_message_at);
      }
      if (a.last_message_at) return -1;
      if (b.last_message_at) return 1;
      return a.full_name.localeCompare(b.full_name);
    });

    const q = search.trim().toLowerCase();
    if (!q) return merged;
    return merged.filter(
      (c) =>
        c.full_name.toLowerCase().includes(q) ||
        c.email.toLowerCase().includes(q) ||
        c.role.toLowerCase().includes(q)
    );
  }, [users, conversations, search]);

  const selectedContact = useMemo(
    () =>
      contacts.find((c) => c.id === selectedUserId) ||
      users.find((u) => u.id === selectedUserId) ||
      null,
    [contacts, users, selectedUserId]
  );

  async function handleSend() {
    const trimmed = draft.trim();
    if (!selectedUserId || !trimmed || isSending) return;
    setError("");
    setIsSending(true);

    try {
      const created = await sendDirectMessage(selectedUserId, trimmed);
      setMessages((prev) => [...prev, created]);
      setDraft("");
      await refreshConversations();
    } catch (err) {
      setError(err.message || "Failed to send message.");
    } finally {
      setIsSending(false);
    }
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h1 className="card-title">Direct Messages</h1>
          <p className="card-subtitle">
            Message any administrator or teacher directly with instant in-app
            and email notifications.
          </p>
        </div>
      </div>

      {error && (
        <div
          className="alert-error"
          role="alert"
          style={{ marginBottom: "1rem" }}
        >
          {error}
        </div>
      )}

      <div
        className={`messages-layout ${
          mobileThreadOpen ? "mobile-thread-open" : ""
        }`}
      >
        <aside className="messages-sidebar" aria-label="Contacts">
          <div className="messages-search-wrap">
            <input
              type="text"
              className="form-input"
              placeholder="Search people..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Search contacts"
            />
          </div>

          <div className="messages-contact-list">
            {isLoadingList ? (
              <p className="muted-text" style={{ padding: "0.75rem" }}>
                Loading contacts...
              </p>
            ) : contacts.length === 0 ? (
              <div className="empty-state" style={{ margin: "0.5rem" }}>
                No matching contacts.
              </div>
            ) : (
              contacts.map((c) => {
                const active = c.id === selectedUserId;
                return (
                  <button
                    key={c.id}
                    type="button"
                    className={`messages-contact-item ${active ? "active" : ""}`}
                    onClick={() => {
                      setError("");
                      setSelectedUserId(c.id);
                      setMobileThreadOpen(true);
                    }}
                  >
                    <div className="messages-contact-top">
                      <span className="messages-contact-name">
                        {c.full_name}
                      </span>
                      {c.unread_count > 0 && (
                        <span className="messages-unread-badge">
                          {c.unread_count > 99 ? "99+" : c.unread_count}
                        </span>
                      )}
                    </div>
                    <div className="messages-contact-meta">
                      <span
                        className={`badge ${
                          c.role === "ADMIN" ? "badge-admin" : "badge-teacher"
                        }`}
                      >
                        {getRoleBadgeText(c.role, c.is_super_admin)}
                      </span>
                      {c.last_message_at && (
                        <span className="muted-text" style={{ fontSize: "0.72rem" }}>
                          {formatMsgTime(c.last_message_at)}
                        </span>
                      )}
                    </div>
                    {c.last_message && (
                      <div className="messages-contact-preview">
                        {c.last_message}
                      </div>
                    )}
                  </button>
                );
              })
            )}
          </div>
        </aside>

        <div className="messages-thread">
          {!selectedContact ? (
            <div className="messages-empty">
              Select a contact on the left to start messaging.
            </div>
          ) : (
            <>
              <div className="messages-thread-header">
                <div className="messages-thread-header-left">
                  <button
                    type="button"
                    className="btn btn-secondary messages-back-btn"
                    onClick={() => setMobileThreadOpen(false)}
                    aria-label="Back to contacts"
                  >
                    ← Back
                  </button>
                  <div style={{ minWidth: 0 }}>
                    <strong>{selectedContact.full_name}</strong>
                    <div
                      className="muted-text"
                      style={{
                        fontSize: "0.8rem",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                    >
                      {selectedContact.email}
                    </div>
                  </div>
                </div>
                <span
                  className={`badge ${
                    selectedContact.role === "ADMIN"
                      ? "badge-admin"
                      : "badge-teacher"
                  }`}
                >
                  {getRoleBadgeText(
                    selectedContact.role,
                    selectedContact.is_super_admin
                  )}
                </span>
              </div>

              <div className="messages-bubble-area">
                {isLoadingThread ? (
                  <p className="muted-text">Loading conversation...</p>
                ) : messages.length === 0 ? (
                  <div className="messages-empty">
                    No messages yet. Say hello to {selectedContact.full_name}!
                  </div>
                ) : (
                  messages.map((m) => {
                    const isMine = m.sender_id === user.id;
                    return (
                      <div
                        key={m.id}
                        className={`message-row ${isMine ? "mine" : "theirs"}`}
                      >
                        <div
                          className={`message-bubble ${
                            isMine ? "mine" : "theirs"
                          }`}
                        >
                          <div className="message-body">{m.body}</div>
                          <div className="message-time">
                            {formatMsgTime(m.created_at)}
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
                <div ref={threadEndRef} />
              </div>

              <div className="messages-composer">
                <textarea
                  className="form-input messages-composer-input"
                  rows={2}
                  maxLength={1000}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder={`Message ${selectedContact.full_name}... (Enter to send, Shift+Enter for newline)`}
                  disabled={isSending}
                />
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={isSending || !draft.trim()}
                  onClick={handleSend}
                >
                  {isSending ? "Sending..." : "Send"}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
