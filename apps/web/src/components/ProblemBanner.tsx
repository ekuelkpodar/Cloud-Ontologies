import type { ProblemBody } from "../api/client";

/** RFC 7807 problem details, including the request id an operator needs to find the request. */
export function ProblemBanner({ problem, onRetry, context }: { problem: ProblemBody; onRetry?: () => void; context?: string }) {
  return (
    <div className="problem" role="alert">
      <p className="problem-title">
        {context ? `${context}: ` : ""}
        {problem.title}
        {problem.status ? ` (HTTP ${problem.status})` : ""}
      </p>
      {problem.detail ? <p className="problem-detail">{problem.detail}</p> : null}
      {problem.errors && problem.errors.length > 0 ? (
        <ul>
          {problem.errors.map((e, i) => (
            <li key={i}>
              <code>{e.field}</code>: {e.problem}
            </li>
          ))}
        </ul>
      ) : null}
      <p className="problem-meta">
        {problem.code ? <>Code: <code>{problem.code}</code> · </> : null}
        Request id: <code>{problem.request_id || "not available"}</code>
        {onRetry ? (
          <button type="button" className="btn small" onClick={onRetry}>
            Retry
          </button>
        ) : null}
      </p>
    </div>
  );
}
