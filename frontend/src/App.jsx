import { useEffect, useState } from "react";
import {
  clearToken,
  demoReset,
  demoRunScenario,
  demoSwitchRole,
  getCurrentUser,
  getToken,
  setUnauthorizedHandler,
} from "./api";
import AdminLeaveApprovalPage from "./components/AdminLeaveApprovalPage";
import AnalyticsPage from "./components/AnalyticsPage";
import DailyTimetablePage from "./components/DailyTimetablePage";
import EngineSettingsPage from "./components/EngineSettingsPage";
import GuidedDemoOverlay from "./components/GuidedDemoOverlay";
import LoginPage from "./components/LoginPage";
import Navbar from "./components/Navbar";
import SubstitutionBoardPage from "./components/SubstitutionBoardPage";
import TeacherClassRequestPage from "./components/TeacherClassRequestPage";
import TeacherLeavePage from "./components/TeacherLeavePage";
import TimetableSetupPage from "./components/TimetableSetupPage";
import { DEMO_STEPS } from "./constants/demoSteps";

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

  const [demoActive, setDemoActive] = useState(() => {
    if (typeof window === "undefined") return false;
    const params = new URLSearchParams(window.location.search);
    return (
      sessionStorage.getItem("demoActive") === "true" ||
      params.get("demo") === "true"
    );
  });
  const [demoStep, setDemoStep] = useState(() => {
    if (typeof window === "undefined") return 0;
    const parsed = Number(sessionStorage.getItem("demoStep") || "0");
    return Number.isFinite(parsed) && parsed >= 0 && parsed < DEMO_STEPS.length
      ? parsed
      : 0;
  });
  const [demoRole, setDemoRole] = useState("admin");
  const [isDemoTransitioning, setIsDemoTransitioning] = useState(false);
  const [demoError, setDemoError] = useState("");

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
    sessionStorage.removeItem("demoActive");
    sessionStorage.removeItem("demoStep");
    setDemoActive(false);
    setDemoStep(0);
    clearToken();
    setUser(null);
  }

  async function handleStartDemo() {
    setDemoError("");
    await demoReset();
    const authData = await demoSwitchRole("admin");
    sessionStorage.setItem("demoActive", "true");
    sessionStorage.setItem("demoStep", "0");
    setDemoRole("admin");
    setDemoStep(0);
    setDemoActive(true);
    setUser(authData.user);
    setActiveTab(DEMO_STEPS[0].tab);
  }

  async function goToDemoStep(nextIndex) {
    if (nextIndex < 0) return;
    if (nextIndex >= DEMO_STEPS.length) {
      await handleExitDemo();
      return;
    }

    const nextStep = DEMO_STEPS[nextIndex];
    setIsDemoTransitioning(true);
    setDemoError("");

    try {
      if (nextStep.scenario) {
        await demoRunScenario(nextStep.scenario);
      }

      if (nextStep.role !== demoRole || !user) {
        const authData = await demoSwitchRole(nextStep.role);
        setDemoRole(nextStep.role);
        setUser(authData.user);
      }

      setDemoStep(nextIndex);
      sessionStorage.setItem("demoStep", String(nextIndex));
      setActiveTab(nextStep.tab);
    } catch (err) {
      setDemoError(err.message || "Failed to prepare demo step.");
    } finally {
      setIsDemoTransitioning(false);
    }
  }

  async function handleExitDemo() {
    setIsDemoTransitioning(true);
    try {
      await demoReset().catch(() => {});
    } finally {
      sessionStorage.removeItem("demoActive");
      sessionStorage.removeItem("demoStep");
      setDemoActive(false);
      setDemoStep(0);
      setDemoError("");
      setIsDemoTransitioning(false);
      clearToken();
      setUser(null);
    }
  }

  if (isCheckingAuth) {
    return (
      <div className="loading-state" role="status">
        Verifying session...
      </div>
    );
  }

  if (!user) {
    return (
      <LoginPage
        onLoginSuccess={handleLoginSuccess}
        onStartDemo={handleStartDemo}
      />
    );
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
          <TimetableSetupPage />
        ) : activeTab === "leave-approvals" && user.role === "ADMIN" ? (
          <AdminLeaveApprovalPage />
        ) : activeTab === "engine-settings" && user.role === "ADMIN" ? (
          <EngineSettingsPage />
        ) : activeTab === "analytics" && user.role === "ADMIN" ? (
          <AnalyticsPage />
        ) : activeTab === "timetable" && user.role === "TEACHER" ? (
          <DailyTimetablePage />
        ) : activeTab === "request-leave" && user.role === "TEACHER" ? (
          <TeacherLeavePage />
        ) : activeTab === "class-request" && user.role === "TEACHER" ? (
          <TeacherClassRequestPage />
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

      {demoActive && (
        <GuidedDemoOverlay
          stepIndex={demoStep}
          isTransitioning={isDemoTransitioning}
          error={demoError}
          onNext={() => goToDemoStep(demoStep + 1)}
          onBack={() => goToDemoStep(demoStep - 1)}
          onExit={handleExitDemo}
          onJumpToTab={setActiveTab}
        />
      )}
    </div>
  );
}
