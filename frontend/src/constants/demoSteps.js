export const DEMO_STEPS = [
  {
    id: "welcome",
    title: "Welcome & Role-Based Workspace",
    role: "admin",
    roleBadge: "ADMIN",
    tab: "substitution-board",
    target: "nav-tabs",
    secondaryTarget: "theme-toggle",
    description:
      "Welcome to the 11-period Automated Substitution Platform. Navigation tabs adapt automatically to your role, while Light and Dark mode preferences persist across sessions.",
    highlights: [
      "Role-locked Admin and Teacher views",
      "Persistent Slate Grey & Oxblood Red theme",
      "Use Arrow keys or buttons below to navigate",
    ],
    tryIt: "Click the Dark / Light theme toggle in the top header to test live theme switching.",
  },
  {
    id: "timetable-import",
    title: "Timetable & CSV/TSV Smart Paste",
    role: "admin",
    roleBadge: "ADMIN",
    tab: "timetable-holidays",
    target: "timetable-import",
    description:
      "Manage the master schedule across 12 faculty (6 CEP-qualified + 6 Standard) and 330 weekly slots. Upload a validated CSV or paste rows directly from Excel or Google Sheets.",
    highlights: [
      "Row-level validation prevents double-booking",
      "Downloadable sample CSV template included",
      "Collapsible Master Timetable Preview below",
    ],
    tryIt: "Click Show Preview below or Download Sample CSV to inspect the 330-slot format.",
  },
  {
    id: "holidays-saturdays",
    title: "Holidays & Working Saturdays",
    role: "admin",
    roleBadge: "ADMIN",
    tab: "timetable-holidays",
    target: "holidays-saturdays",
    description:
      "Declared holidays block leave intake (HTTP 422) and appear across all calendars. Working Saturdays can follow any weekday in either Regular (P1–P11) or CEP-Only (P1–P9, 11-D/E/F) mode.",
    highlights: [
      "CEP-Only Saturdays exclude non-CEP faculty automatically",
      "Regular Saturdays run full 11-period schedules",
    ],
    tryIt: "Try switching the Working Saturday Type dropdown to see Regular vs. CEP-Only options.",
  },
  {
    id: "teacher-weekly-grid",
    title: "Teacher Weekly Grid & Bell Schedule",
    role: "std_teacher",
    roleBadge: "TEACHER (STD)",
    tab: "timetable",
    target: "teacher-timetable",
    description:
      "Teachers inspect their Monday–Saturday schedule with exact 40-minute bell timings and break dividers. Mobile view automatically defaults to thumb-friendly Single Day cards.",
    highlights: [
      "Monday–Saturday columns always visible",
      "Color-coded Regular, Leave, Substitution, and Free slots",
    ],
    tryIt: "Click any period cell in the grid to open the Period Inspector, or switch to Single Day List.",
  },
  {
    id: "custom-period-leave",
    title: "Custom Period-Range & Unplanned Leave",
    role: "std_teacher",
    roleBadge: "TEACHER (STD)",
    tab: "request-leave",
    target: "teacher-leave-form",
    description:
      "Submit either a Full Day (P1–P11) or a Custom Period Range (P_start–P_end) leave. Urgent Unplanned Leaves activate immediately (AUTO_ACTIVE) and supersede overlapping PENDING requests.",
    highlights: [
      "Overlap checks validate both date and period range",
      "Unplanned leaves trigger instant substitution generation",
    ],
    tryIt: "Select Custom Period Range to pick From/To periods, or switch to the Unplanned Leave tab.",
  },
  {
    id: "class-requests",
    title: "Voluntary Class Requests & Tie-Breaking",
    role: "std_teacher",
    roleBadge: "TEACHER (STD)",
    tab: "class-request",
    target: "class-requests",
    scenario: "class-request-tiebreak",
    description:
      "Teachers can volunteer to cover extra periods for a target Grade and Section (Subject is informational). Competing OPEN requests break ties strictly by earliest submission timestamp.",
    highlights: [
      "+150 priority bonus in substitution matching",
      "Excluded from max_weekly_subs workload caps",
    ],
    tryIt: "Open the Grade, Section, and Subject dropdowns or inspect the competing Grade 10-A requests below.",
  },
  {
    id: "leave-approvals",
    title: "Admin Leave Approvals & Unplanned Audit",
    role: "admin",
    roleBadge: "ADMIN",
    tab: "leave-approvals",
    target: "leave-approvals",
    scenario: "pending-and-unplanned",
    description:
      "Administrators review PENDING custom-period planned leaves alongside instant UNPLANNED notices. Approving a planned leave immediately queues substitutions on the Board.",
    highlights: [
      "Custom period ranges displayed clearly (e.g., P2 – P4)",
      "One-click Audit Ack for unplanned leave notices",
    ],
    tryIt: "Click the UNPLANNED filter tab or click Audit Ack on an unplanned leave card.",
  },
  {
    id: "substitution-board",
    title: "4-Tier Substitution Board & Manual Override",
    role: "admin",
    roleBadge: "ADMIN",
    tab: "substitution-board",
    target: "substitution-board",
    scenario: "published-cascade",
    description:
      "View all 11 periods in a sticky-column matrix. The engine ranks free faculty using Class Request (+150), Exact Class (+100), Same Grade (+50), and Weekly Load (-20/sub) scoring.",
    highlights: [
      "CEP periods (P10–P11 / 11-D–F) prioritize CEP-qualified staff",
      "Click any absent/sub cell to override with cap warnings",
    ],
    tryIt: "Click any absent or substitution cell in the matrix to open the Override modal and inspect scores.",
  },
  {
    id: "publish-locking",
    title: "Published Slot Locking & Mid-Day Cascade",
    role: "admin",
    roleBadge: "ADMIN",
    tab: "substitution-board",
    target: "publish-btn",
    description:
      "Click Confirm & Publish to notify assigned substitutes and reveal duties on their timetables. Mid-day re-runs keep PUBLISHED slots locked while newly absent periods appear as DRAFT.",
    highlights: [
      "Overriding a published slot reverts only that slot to DRAFT",
      "If a published substitute later takes leave, it cascades automatically",
    ],
    tryIt: "Click Confirm & Publish to lock and notify teachers, or toggle Filter: Absences Only.",
  },
  {
    id: "teacher-ack",
    title: "Teacher Duty Acknowledgment & Notifications",
    role: "cep_teacher",
    roleBadge: "TEACHER (CEP)",
    tab: "timetable",
    target: "assigned-duties",
    secondaryTarget: "notifications-bell",
    description:
      "Teachers receive wrapped in-app notifications (with a non-destructive Clear button) and can acknowledge assigned relief duties with one tap, updating the Admin board to Acknowledged ✓.",
    highlights: [
      "Unpublished DRAFTs stay hidden from teachers until published",
      "Acknowledging notifies Administrators in real time",
    ],
    tryIt: "Click the Notification Bell in the header or click Acknowledge on a published duty.",
  },
  {
    id: "engine-settings",
    title: "Configurable Engine Settings",
    role: "admin",
    roleBadge: "ADMIN",
    tab: "engine-settings",
    target: "engine-settings",
    description:
      "Tune scoring weights and hard workload guardrails at any time without code changes. Default limits cap regular substitutions at 6 per week and 3 consecutive periods.",
    highlights: [
      "Adjust Exact Class, Same Grade, and Weekly Penalty weights",
      "One-click Reset to Defaults",
    ],
    tryIt: "Adjust any scoring weight or cap and click Save Settings to update the live engine.",
  },
  {
    id: "analytics-print",
    title: "Analytics Split & Official 6-Column Print Roster",
    role: "admin",
    roleBadge: "ADMIN",
    tab: "analytics",
    target: "analytics-kpis",
    description:
      "Track coverage rates, Standard vs. Class Request substitution splits, and per-teacher weekly fairness bars. Export CSV reports or print the clean 6-column landscape sign-off roster from the Board.",
    highlights: [
      "Standard vs. Class Request breakdown in KPIs and CSV",
      "Print mode hides score/publish columns and status pills",
    ],
    tryIt:
      "Click Export Summary CSV here, or jump to the Substitution Board tab and click Print Daily Roster to preview the 6-column sheet.",
    actionTab: "substitution-board",
    actionLabel: "Go to Substitution Board",
  },
];
