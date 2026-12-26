import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api";

export type RequestState<T> =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: T };

/** Runs one request at a time: starting again or unmounting cancels the previous one. */
export function useRequest<T>(send: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<RequestState<T>>({ status: "idle" });
  const controller = useRef<AbortController>(null);

  const start = useCallback(() => {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    setState({ status: "loading" });
    send(current.signal).then(
      (data) => {
        if (!current.signal.aborted) setState({ status: "ready", data });
      },
      (error: unknown) => {
        if (current.signal.aborted) return;
        if (!(error instanceof ApiError)) console.error(error);
        const message = error instanceof ApiError ? error.message : "Something went wrong.";
        setState({ status: "error", message });
      },
    );
  }, [send]);

  useEffect(() => () => controller.current?.abort(), []);

  return { state, start };
}
