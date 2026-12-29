import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api";

export type RequestState<T> =
  | { status: "idle" }
  | { status: "loading"; progress: number }
  | { status: "error"; message: string }
  | { status: "ready"; data: T };

/**
 * Runs one request at a time: starting again or unmounting cancels the previous one.
 * `progress` goes from 0 to 1, and stays 0 for requests that do not report any.
 */
export function useRequest<T>(
  send: (signal: AbortSignal, onProgress: (progress: number) => void) => Promise<T>,
) {
  const [state, setState] = useState<RequestState<T>>({ status: "idle" });
  const controller = useRef<AbortController>(null);

  const start = useCallback(() => {
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    const onProgress = (progress: number) => {
      if (!current.signal.aborted) setState({ status: "loading", progress });
    };
    onProgress(0);
    send(current.signal, onProgress).then(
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

  const cancel = useCallback(() => {
    controller.current?.abort();
    setState({ status: "idle" });
  }, []);

  useEffect(() => () => controller.current?.abort(), []);

  return { state, start, cancel };
}
