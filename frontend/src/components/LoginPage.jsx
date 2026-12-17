import { useState } from "react";
import { login } from "../api";

export default function LoginPage({ onLoginSuccess, onStartDemo }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isStartingDemo, setIsStartingDemo] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setIsSubmitting(true);

    try {
      const data = await login(email.trim(), password);
      onLoginSuccess(data.user);
    } catch (err) {
      setError(err.message || "Unable to sign in. Please check your credentials.");
    } finally {
      setIsSubmitting(false);
    }
  }

  function fillDemo(demoEmail, demoPassword) {
    setEmail(demoEmail);
    setPassword(demoPassword);
    setError("");
  }

  async function handleStartDemoClick() {
    if (!onStartDemo) return;
    setError("");
    setIsStartingDemo(true);
    try {
      await onStartDemo();
    } catch (err) {
      setError(
        err.message ||
          "Guided Demo is unavailable. Ensure the backend is running with DEMO_MODE=true."
      );
    } finally {
      setIsStartingDemo(false);
    }
  }

  return (
    <div className="auth-wrapper">
      <div className="card auth-card">
        <div className="auth-header">
          <h1>Automated Substitution Platform</h1>
          <p>Sign in with your school account to continue</p>
        </div>

        <form className="form-stack" onSubmit={handleSubmit}>
          {error && (
            <div className="alert-error" role="alert">
              {error}
            </div>
          )}

          <div className="form-field">
            <label className="form-label" htmlFor="login-email">
              Email
            </label>
            <input
              id="login-email"
              type="email"
              className="form-input"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@school.edu"
              autoComplete="email"
              required
            />
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="login-password">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              className="form-input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              autoComplete="current-password"
              required
            />
          </div>

          <button
            type="submit"
            className="btn btn-primary btn-full"
            disabled={isSubmitting || isStartingDemo}
          >
            {isSubmitting ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div className="auth-divider" aria-hidden="true">
          <span>or</span>
        </div>

        <button
          type="button"
          className="btn btn-secondary btn-full btn-demo-entry"
          disabled={isSubmitting || isStartingDemo}
          onClick={handleStartDemoClick}
        >
          {isStartingDemo ? "Starting Guided Demo..." : "Start Guided Demo"}
        </button>

        <div className="demo-fill-group">
          <p className="demo-fill-label">Quick Demo Fill</p>
          <div className="demo-fill-actions">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => fillDemo("admin@school.edu", "admin123")}
              disabled={isSubmitting}
            >
              Fill Admin Demo
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => fillDemo("teacher1@school.edu", "teacher123")}
              disabled={isSubmitting}
            >
              Fill Teacher Demo
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
