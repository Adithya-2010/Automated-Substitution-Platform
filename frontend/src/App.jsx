import { useEffect, useState } from "react";
import {
  clearToken,
  getCurrentUser,
  getToken,
  setUnauthorizedHandler,
} from "./api";
import AdminLeaveApprovalPage from "./components/AdminLeaveApprovalPage";
import AnalyticsPage from "./components/AnalyticsPage";
import DailyTimetablePage from "./components/DailyTimetablePage";
import EngineSettingsPage from "./components/EngineSettingsPage";
import LoginPage from "./components/LoginPage";
import MessagesPage from "./components/MessagesPage";
import Navbar from "./components/Navbar";
import SubstitutionBoardPage from "./components/SubstitutionBoardPage";
import TeacherClassRequestPage from "./components/TeacherClassRequestPage";
import TeacherLeavePage from "./components/TeacherLeavePage";
import TimetableSetupPage from "./components/TimetableSetupPage";

const TAB_PLACEHOLDERS = {
  timetable: {
    title: "My Timetable",
    description:
      "View your daily regular periods alongside confirmed substitution assignments.",
    sprint: "Sprint 1 (S1-04)",
  },
  "request-leave": {
    title: "Request Leave",
    description:
      "Submit Planned Leave Requests (with recommended substitutes) or immediate Unplanned Leave Notices.",
    sprint: "Sprint 2",
  },
  "class-request": {
    title: "Class Request",
    description:
      "Log voluntary Class Requests to receive priority consideration for extra syllabus periods.",
    sprint: "Sprint 2",
  },
  "substitution-board": {
    title: "Substitution Board",
    description:
      "Generate daily substitutions, review candidate scores, override slots, and confirm the timetable.",
    sprint: "Sprint 3",
  },
  "leave-approvals": {
    title: "Leave Approvals",
    description:
      "Approve or reject pending Planned Leaves and acknowledge Unplanned Leave Notices.",
    sprint: "Sprint 2",
  },
  "timetable-holidays": {
    title: "Timetable & Holidays",
    description:
      "Upload the master timetable CSV and toggle school holiday / no-school dates.",
    sprint: "Sprint 1 (S1-03)",
  },
  "engine-settings": {
    title: "Engine Settings",
    description:
      "Configure scoring weights, consecutive-period caps, and weekly substitution limits.",
    sprint: "Sprint 3",
  },
  analytics: {
    title: "Analytics",
    description:
      "Track Period 1 coverage, workload fairness, leave trends, and export CSV summaries.",
    sprint: "Sprint 4",
  },
};

function getDefaultTab(role) {
  return role === "ADMIN" ? "substitution-board" : "timetable";
}

function getInitialTheme() {
  const saved = localStorage.getItem("theme");
  if (saved === "light" || saved === "dark") {
    return saved;
  }
  if (
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
  ) {
    return "dark";
  }
  return "light";
}

export default function App() {
  const [user, setUser] = useState(null);
  const [activeTab, setActiveTab] = useState("timetable");
  const [isCheckingAuth, setIsCheckingAuth] = useState(() => Boolean(getToken()));
  const [theme, setTheme] = useState(getInitialTheme);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("theme", theme);
  }, [theme]);

  function handleToggleTheme() {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  }

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setIsCheckingAuth(false);
      return;
    }

    let cancelled = false;
    getCurrentUser()
      .then((me) => {
        if (!cancelled) {
          setUser(me);
          setActiveTab(getDefaultTab(me.role));
        }
      })
      .catch(() => {
        if (!cancelled) {
          clearToken();
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsCheckingAuth(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  function handleLoginSuccess(loggedInUser) {
    setUser(loggedInUser);
    setActiveTab(getDefaultTab(loggedInUser.role));
  }

  function handleLogout() {
    clearToken();
    setUser(null);
  }

  if (isCheckingAuth) {
    return (
      <div className="loading-state" role="status">
        Verifying session...
      </div>
    );
  }

  if (!user) {
    return <LoginPage onLoginSuccess={handleLoginSuccess} />;
  }

  const currentView =
    TAB_PLACEHOLDERS[activeTab] || TAB_PLACEHOLDERS[getDefaultTab(user.role)];

  return (
    <div className="app-shell">
      <Navbar
        user={user}
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        onLogout={handleLogout}
        theme={theme}
        onToggleTheme={handleToggleTheme}
      />

      <main className="main-container">
        {activeTab === "substitution-board" && user.role === "ADMIN" ? (
          <SubstitutionBoardPage />
        ) : activeTab === "timetable-holidays" && user.role === "ADMIN" ? (
          <TimetableSetupPage user={user} />
        ) : activeTab === "leave-approvals" && user.role === "ADMIN" ? (
          <AdminLeaveApprovalPage />
        ) : activeTab === "engine-settings" && user.role === "ADMIN" ? (
          <EngineSettingsPage user={user} />
        ) : activeTab === "analytics" && user.role === "ADMIN" ? (
          <AnalyticsPage />
        ) : activeTab === "timetable" && user.role === "TEACHER" ? (
          <DailyTimetablePage />
        ) : activeTab === "request-leave" && user.role === "TEACHER" ? (
          <TeacherLeavePage />
        ) : activeTab === "class-request" && user.role === "TEACHER" ? (
          <TeacherClassRequestPage />
        ) : activeTab === "messages" ? (
          <MessagesPage user={user} />
        ) : (
          <section className="card">
            <div className="card-header">
              <div>
                <h1 className="card-title">{currentView.title}</h1>
                <p className="card-subtitle">{currentView.description}</p>
              </div>
              <span className="badge badge-neutral">{currentView.sprint}</span>
            </div>

            <div className="placeholder-note">
              Placeholder view for <strong>{currentView.title}</strong>. This
              section will be wired to its API endpoints in {currentView.sprint}
              .
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
