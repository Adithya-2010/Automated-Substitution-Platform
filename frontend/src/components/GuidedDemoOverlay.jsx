import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { DEMO_STEPS } from "../constants/demoSteps";

const PAD = 8;

function measureTarget(selectorName) {
  if (!selectorName || typeof document === "undefined") return null;
  const el = document.querySelector(`[data-demo="${selectorName}"]`);
  if (!el) return null;
  const rect = el.getBoundingClientRect();
  if (rect.width === 0 && rect.height === 0) return null;
  return {
    el,
    top: Math.max(4, rect.top - PAD),
    left: Math.max(4, rect.left - PAD),
    width: Math.min(window.innerWidth - 8, rect.width + PAD * 2),
    height: Math.min(window.innerHeight - 8, rect.height + PAD * 2),
  };
}

export default function GuidedDemoOverlay({
  stepIndex,
  isTransitioning,
  error,
  onNext,
  onBack,
  onExit,
  onJumpToTab,
}) {
  const step = DEMO_STEPS[stepIndex] || DEMO_STEPS[0];
  const totalSteps = DEMO_STEPS.length;
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === totalSteps - 1;

  const [isMinimized, setIsMinimized] = useState(false);
  const [primaryRect, setPrimaryRect] = useState(null);
  const [secondaryRect, setSecondaryRect] = useState(null);
  const [viewport, setViewport] = useState(() => ({
    w: typeof window !== "undefined" ? window.innerWidth : 1280,
    h: typeof window !== "undefined" ? window.innerHeight : 800,
  }));

  const updateMeasurements = useCallback(() => {
    setViewport({ w: window.innerWidth, h: window.innerHeight });
    setPrimaryRect(measureTarget(step.target));
    setSecondaryRect(
      step.secondaryTarget ? measureTarget(step.secondaryTarget) : null
    );
  }, [step.target, step.secondaryTarget]);

  // Smooth-scroll target into view when step changes or transition finishes
  useEffect(() => {
    if (isTransitioning || isMinimized) return;
    let timerId = null;

    const attemptScroll = () => {
      const el = document.querySelector(`[data-demo="${step.target}"]`);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
      }
      updateMeasurements();
    };

    attemptScroll();
    timerId = window.setTimeout(updateMeasurements, 280);
    const secondTimer = window.setTimeout(updateMeasurements, 600);

    return () => {
      if (timerId) window.clearTimeout(timerId);
      window.clearTimeout(secondTimer);
    };
  }, [stepIndex, step.target, isTransitioning, isMinimized, updateMeasurements]);

  useLayoutEffect(() => {
    let rafId = null;
    const scheduleMeasure = () => {
      if (rafId !== null) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        updateMeasurements();
      });
    };

    window.addEventListener("resize", scheduleMeasure);
    window.addEventListener("scroll", scheduleMeasure, true);

    let resizeObserver = null;
    if (typeof ResizeObserver !== "undefined" && document.body) {
      resizeObserver = new ResizeObserver(scheduleMeasure);
      resizeObserver.observe(document.body);
    }

    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", scheduleMeasure);
      window.removeEventListener("scroll", scheduleMeasure, true);
      if (resizeObserver) resizeObserver.disconnect();
    };
  }, [updateMeasurements]);

  // Keyboard navigation (disabled while typing inside form inputs)
  useEffect(() => {
    function handleKeyDown(e) {
      const target = e.target;
      const tag = target?.tagName?.toLowerCase();
      if (
        tag === "input" ||
        tag === "textarea" ||
        tag === "select" ||
        target?.isContentEditable
      ) {
        return;
      }
      if (isTransitioning) return;

      if (e.key === "ArrowRight") {
        e.preventDefault();
        onNext();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        if (!isFirst) onBack();
      } else if (e.key === "Escape") {
        e.preventDefault();
        onExit();
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isFirst, isTransitioning, onBack, onExit, onNext]);

  const isMobile = viewport.w <= 768;
  const progressPct = Math.round(((stepIndex + 1) / totalSteps) * 100);

  // Compute popover placement for desktop
  let popoverStyle = {};
  let arrowDir = "none";
  if (!isMobile && primaryRect) {
    const cardW = Math.min(410, viewport.w - 32);
    const estCardH = 290;
    const spaceBelow = viewport.h - (primaryRect.top + primaryRect.height);
    const spaceAbove = primaryRect.top;

    let left = primaryRect.left + primaryRect.width / 2 - cardW / 2;
    left = Math.max(16, Math.min(left, viewport.w - cardW - 16));

    if (spaceBelow >= estCardH + 16) {
      popoverStyle = {
        top: `${primaryRect.top + primaryRect.height + 14}px`,
        left: `${left}px`,
        width: `${cardW}px`,
      };
      arrowDir = "top";
    } else if (spaceAbove >= estCardH + 16) {
      popoverStyle = {
        bottom: `${viewport.h - primaryRect.top + 14}px`,
        left: `${left}px`,
        width: `${cardW}px`,
      };
      arrowDir = "bottom";
    } else {
      // Fallback: anchor neatly at bottom-right/center without clipping
      popoverStyle = {
        bottom: "20px",
        right: "20px",
        width: `${cardW}px`,
      };
      arrowDir = "none";
    }
  } else if (!isMobile) {
    popoverStyle = {
      top: "50%",
      left: "50%",
      transform: "translate(-50%, -50%)",
      width: `${Math.min(420, viewport.w - 32)}px`,
    };
  }

  if (isMinimized) {
    return (
      <div
        className="demo-overlay-root no-print"
        role="region"
        aria-label="Guided Demo Controls"
      >
        <div className="demo-minimized-pill">
          <button
            type="button"
            className="btn btn-secondary demo-pill-btn"
            disabled={isFirst || isTransitioning}
            onClick={onBack}
            aria-label="Previous step"
            title="Previous step"
          >
            &lt;
          </button>
          <span className="demo-pill-label">
            Step {stepIndex + 1}/{totalSteps} • {step.title}
          </span>
          <button
            type="button"
            className="btn btn-secondary demo-pill-btn"
            disabled={isTransitioning}
            onClick={onNext}
            aria-label={isLast ? "Finish and reset" : "Next step"}
            title={isLast ? "Finish & Reset" : "Next step"}
          >
            &gt;
          </button>
          <button
            type="button"
            className="btn btn-primary demo-pill-btn"
            onClick={() => setIsMinimized(false)}
          >
            Expand
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      className="demo-overlay-root no-print"
      role="dialog"
      aria-modal="false"
      aria-label={`Guided Demo: ${step.title}`}
    >
      {/* Dimmed SVG Spotlight Backdrop (pointer-events: none so UI stays clickable) */}
      <svg
        className="demo-spotlight-svg"
        width={viewport.w}
        height={viewport.h}
        aria-hidden="true"
      >
        <defs>
          <mask id="demo-spotlight-mask">
            <rect x="0" y="0" width={viewport.w} height={viewport.h} fill="white" />
            {primaryRect && (
              <rect
                x={primaryRect.left}
                y={primaryRect.top}
                width={primaryRect.width}
                height={primaryRect.height}
                rx="10"
                ry="10"
                fill="black"
              />
            )}
            {secondaryRect && (
              <rect
                x={secondaryRect.left}
                y={secondaryRect.top}
                width={secondaryRect.width}
                height={secondaryRect.height}
                rx="10"
                ry="10"
                fill="black"
              />
            )}
          </mask>
        </defs>
        <rect
          x="0"
          y="0"
          width={viewport.w}
          height={viewport.h}
          fill="rgba(15, 23, 42, 0.42)"
          mask="url(#demo-spotlight-mask)"
        />
      </svg>

      {/* Crisp Oxblood Red Cutout Rings */}
      {primaryRect && (
        <div
          className="demo-spotlight-ring"
          style={{
            top: `${primaryRect.top}px`,
            left: `${primaryRect.left}px`,
            width: `${primaryRect.width}px`,
            height: `${primaryRect.height}px`,
          }}
          aria-hidden="true"
        />
      )}
      {secondaryRect && (
        <div
          className="demo-spotlight-ring"
          style={{
            top: `${secondaryRect.top}px`,
            left: `${secondaryRect.left}px`,
            width: `${secondaryRect.width}px`,
            height: `${secondaryRect.height}px`,
          }}
          aria-hidden="true"
        />
      )}

      {/* Guided Demo Popover Card */}
      <div
        className={`demo-popover-card ${
          isMobile ? "demo-popover-mobile" : ""
        } ${arrowDir !== "none" ? `demo-arrow-${arrowDir}` : ""}`}
        style={isMobile ? undefined : popoverStyle}
      >
        <div className="demo-popover-header">
          <span
            className={`badge ${
              step.role === "admin" ? "badge-admin" : "badge-teacher"
            }`}
          >
            {step.roleBadge}
          </span>
          <div className="demo-header-right">
            <span className="demo-step-counter">
              Step {stepIndex + 1} of {totalSteps}
            </span>
            <button
              type="button"
              className="btn btn-secondary demo-minimize-btn"
              onClick={() => setIsMinimized(true)}
              aria-label="Minimize guide"
              title="Minimize guide to interact freely"
            >
              —
            </button>
          </div>
        </div>

        <div className="demo-progress-track" aria-hidden="true">
          <div
            className="demo-progress-fill"
            style={{ width: `${progressPct}%` }}
          />
        </div>

        <h2 className="demo-popover-title">{step.title}</h2>

        {isTransitioning ? (
          <div className="demo-transition-status" role="status">
            Preparing step...
          </div>
        ) : (
          <>
            {error && (
              <div
                className="alert-error"
                role="alert"
                style={{ marginBottom: "0.65rem" }}
              >
                {error}
              </div>
            )}

            <p className="demo-popover-desc">{step.description}</p>

            {step.highlights && step.highlights.length > 0 && (
              <ul className="demo-popover-highlights">
                {step.highlights.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            )}

            {step.tryIt && (
              <div className="demo-try-it-box">
                <div>
                  <strong>Try it:</strong> {step.tryIt}
                </div>
                {step.actionTab && onJumpToTab && (
                  <button
                    type="button"
                    className="btn btn-secondary demo-shortcut-btn"
                    onClick={() => onJumpToTab(step.actionTab)}
                  >
                    {step.actionLabel || "Open Tab"}
                  </button>
                )}
              </div>
            )}
          </>
        )}

        <div className="demo-popover-footer">
          <button
            type="button"
            className="btn btn-secondary demo-btn-sm"
            disabled={isTransitioning}
            onClick={onExit}
          >
            Skip / Exit Demo
          </button>

          <div className="demo-footer-nav">
            <button
              type="button"
              className="btn btn-secondary demo-btn-sm"
              disabled={isFirst || isTransitioning}
              onClick={onBack}
            >
              Back
            </button>
            <button
              type="button"
              className="btn btn-primary demo-btn-sm"
              disabled={isTransitioning}
              onClick={onNext}
            >
              {isLast ? "Finish & Reset" : "Next"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
