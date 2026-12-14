type EmptyStateKind = "empty" | "loading" | "error";

interface StatePanelProps {
  kind?: EmptyStateKind;
  title: string;
  body: string;
  actionLabel?: string;
  onAction?: () => void;
}

export function StatePanel({
  kind = "empty",
  title,
  body,
  actionLabel,
  onAction,
}: StatePanelProps) {
  return (
    <section
      className={kind === "error" ? "state error" : "state"}
      aria-busy={kind === "loading"}
      aria-live="polite"
    >
      <h2>{title}</h2>
      <p>{body}</p>
      {actionLabel && onAction ? (
        <button type="button" onClick={onAction} className="primary">
          {actionLabel}
        </button>
      ) : null}
    </section>
  );
}
