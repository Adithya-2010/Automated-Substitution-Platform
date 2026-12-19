import { useEffect, useState } from "react";
import { getEngineSettings, updateEngineSettings } from "../api";

const DEFAULT_SETTINGS = {
  w_exact_class: 100,
  w_same_grade: 50,
  w_weekly_penalty: 20,
  max_consecutive_periods: 3,
  max_weekly_subs: 6,
};

export default function EngineSettingsPage({ user }) {
  const isSuperAdmin = Boolean(user?.is_super_admin);
  const [form, setForm] = useState(DEFAULT_SETTINGS);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    setError("");

    getEngineSettings()
      .then((data) => {
        if (!cancelled) {
          setForm({
            w_exact_class: data.w_exact_class,
            w_same_grade: data.w_same_grade,
            w_weekly_penalty: data.w_weekly_penalty,
            max_consecutive_periods: data.max_consecutive_periods,
            max_weekly_subs: data.max_weekly_subs,
          });
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message || "Failed to load engine settings.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  function handleChange(field, value) {
    setForm((prev) => ({
      ...prev,
      [field]: value === "" ? "" : Number(value),
    }));
    setError("");
    setSuccess("");
  }

  function handleResetDefaults() {
    setForm(DEFAULT_SETTINGS);
    setError("");
    setSuccess(
      "Default values restored in the form. Click Save Settings to apply."
    );
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setSuccess("");

    const payload = {
      w_exact_class: Number(form.w_exact_class),
      w_same_grade: Number(form.w_same_grade),
      w_weekly_penalty: Number(form.w_weekly_penalty),
      max_consecutive_periods: Number(form.max_consecutive_periods),
      max_weekly_subs: Number(form.max_weekly_subs),
    };

    if (
      Number.isNaN(payload.w_exact_class) ||
      Number.isNaN(payload.w_same_grade) ||
      Number.isNaN(payload.w_weekly_penalty) ||
      Number.isNaN(payload.max_consecutive_periods) ||
      Number.isNaN(payload.max_weekly_subs)
    ) {
      setError("All settings fields must be valid numbers.");
      return;
    }

    setIsSaving(true);
    try {
      const updated = await updateEngineSettings(payload);
      setForm({
        w_exact_class: updated.w_exact_class,
        w_same_grade: updated.w_same_grade,
        w_weekly_penalty: updated.w_weekly_penalty,
        max_consecutive_periods: updated.max_consecutive_periods,
        max_weekly_subs: updated.max_weekly_subs,
      });
      setSuccess("Engine settings saved successfully.");
    } catch (err) {
      setError(err.message || "Could not save engine settings.");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h1 className="card-title">Substitution Engine Settings</h1>
          <p className="card-subtitle">
            Configure candidate scoring weights and hard workload limits used
            when generating daily substitutions.
          </p>
        </div>
      </div>

      {isLoading ? (
        <p className="muted-text">Loading engine settings...</p>
      ) : (
        <form className="form-stack" onSubmit={handleSubmit}>
          {!isSuperAdmin && (
            <div className="alert-warning" role="status">
              Read-only: Super Admin access required to modify engine settings.
            </div>
          )}
          {error && (
            <div className="alert-error" role="alert">
              {error}
            </div>
          )}
          {success && (
            <div className="alert-success" role="status">
              {success}
            </div>
          )}

          <div className="two-col-grid">
            {/* Section 1: Candidate Scoring Weights */}
            <div className="leave-card">
              <div>
                <h2 className="card-title" style={{ fontSize: "1.05rem" }}>
                  Candidate Scoring Weights
                </h2>
                <p className="card-subtitle">
                  Higher match weights increase a free teacher&apos;s candidate
                  score; the weekly load penalty reduces it for each standard
                  substitution already assigned that week.
                </p>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="w-exact-class">
                  Exact Class / Subject Match Weight
                </label>
                <input
                  id="w-exact-class"
                  type="number"
                  min={0}
                  step={1}
                  className="form-input"
                  value={form.w_exact_class}
                  onChange={(e) =>
                    handleChange("w_exact_class", e.target.value)
                  }
                  disabled={!isSuperAdmin}
                  required
                />
                <span className="muted-text">
                  Bonus points if the candidate already teaches this exact grade
                  and section (default: 100).
                </span>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="w-same-grade">
                  Same Grade Match Weight
                </label>
                <input
                  id="w-same-grade"
                  type="number"
                  min={0}
                  step={1}
                  className="form-input"
                  value={form.w_same_grade}
                  onChange={(e) => handleChange("w_same_grade", e.target.value)}
                  disabled={!isSuperAdmin}
                  required
                />
                <span className="muted-text">
                  Non-cumulative bonus if the candidate teaches the same grade
                  in a different section (default: 50).
                </span>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="w-weekly-penalty">
                  Weekly Substitution Load Penalty
                </label>
                <input
                  id="w-weekly-penalty"
                  type="number"
                  min={0}
                  step={1}
                  className="form-input"
                  value={form.w_weekly_penalty}
                  onChange={(e) =>
                    handleChange("w_weekly_penalty", e.target.value)
                  }
                  disabled={!isSuperAdmin}
                  required
                />
                <span className="muted-text">
                  Points subtracted per standard substitution already taken this
                  week (default: 20).
                </span>
              </div>
            </div>

            {/* Section 2: Hard Workload Guardrails */}
            <div className="leave-card">
              <div>
                <h2 className="card-title" style={{ fontSize: "1.05rem" }}>
                  Hard Workload Guardrails
                </h2>
                <p className="card-subtitle">
                  Automated engine allocations skip any teacher who would exceed
                  these consecutive-period or weekly caps.
                </p>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="max-consecutive">
                  Max Consecutive Periods
                </label>
                <input
                  id="max-consecutive"
                  type="number"
                  min={1}
                  step={1}
                  className="form-input"
                  value={form.max_consecutive_periods}
                  onChange={(e) =>
                    handleChange("max_consecutive_periods", e.target.value)
                  }
                  disabled={!isSuperAdmin}
                  required
                />
                <span className="muted-text">
                  Maximum back-to-back teaching periods per day including
                  regular classes and substitutions (default: 3).
                </span>
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="max-weekly-subs">
                  Max Weekly Substitutions
                </label>
                <input
                  id="max-weekly-subs"
                  type="number"
                  min={1}
                  step={1}
                  className="form-input"
                  value={form.max_weekly_subs}
                  onChange={(e) =>
                    handleChange("max_weekly_subs", e.target.value)
                  }
                  disabled={!isSuperAdmin}
                  required
                />
                <span className="muted-text">
                  Maximum standard substitutions assigned to a teacher per week
                  (default: 6).
                </span>
              </div>
            </div>
          </div>

          {isSuperAdmin && (
            <div className="button-row">
              <button
                type="submit"
                className="btn btn-primary"
                disabled={isSaving}
              >
                {isSaving ? "Saving..." : "Save Settings"}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleResetDefaults}
                disabled={isSaving}
              >
                Reset to Defaults
              </button>
            </div>
          )}
        </form>
      )}
    </section>
  );
}
