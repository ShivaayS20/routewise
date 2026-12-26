interface Props {
  state: { status: "loading" } | { status: "error"; message: string };
  loadingText: string;
  onRetry: () => void;
}

export function RequestStatus({ state, loadingText, onRetry }: Props) {
  if (state.status === "loading") return <p role="status">{loadingText}</p>;
  return (
    <div role="alert" className="error">
      <p>{state.message}</p>
      <button type="button" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}
