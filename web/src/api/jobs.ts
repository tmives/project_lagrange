// Following a long-running job on the server: its status as it changes,
// over server-sent events, with polling as the fallback.
import type { JobState, JobStatus } from "./types";

const FINISHED: readonly JobState[] = ["done", "failed", "cancelled"];

export function isFinished(state: JobState): boolean {
  return FINISHED.includes(state);
}

/** The part of the browser's EventSource that following a job uses. */
export interface EventStream {
  addEventListener(type: string, listener: (event: { data: string }) => void): void;
  onerror: ((event: unknown) => void) | null;
  close(): void;
}

export interface FollowOptions {
  /** Opens the stream of a job's events; null where there is no EventSource. */
  open?: (url: string) => EventStream | null;
  /** Fetches a job's status once. */
  fetchStatus: (id: string) => Promise<JobStatus>;
  pollMs?: number;
  /** Called if the job can no longer be followed (the server is gone, or has forgotten the job). */
  onLost?: (message: string) => void;
}

function browserStream(url: string): EventStream | null {
  return typeof EventSource === "undefined" ? null : (new EventSource(url) as unknown as EventStream);
}

/**
 * Calls `onStatus` with the job's status now and at every change until the
 * job has ended. Returns a function that stops following; the job itself
 * goes on.
 *
 * The stream is the server's push channel. If it cannot be opened or breaks
 * before the job has ended, the status is polled instead, so a proxy that
 * buffers the stream costs latency and nothing else.
 */
export function followJob(id: string, onStatus: (status: JobStatus) => void, options: FollowOptions): () => void {
  const pollMs = options.pollMs ?? 1000;
  let stopped = false;
  let stream: EventStream | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const stop = () => {
    stopped = true;
    stream?.close();
    stream = null;
    if (timer !== null) clearTimeout(timer);
  };

  const deliver = (status: JobStatus) => {
    if (stopped) return;
    onStatus(status);
    if (isFinished(status.state)) stop();
  };

  const poll = () => {
    if (stopped) return;
    options
      .fetchStatus(id)
      .then((status) => {
        deliver(status);
        if (!stopped) timer = setTimeout(poll, pollMs);
      })
      .catch((error: unknown) => {
        if (stopped) return;
        stop();
        options.onLost?.(error instanceof Error ? error.message : String(error));
      });
  };

  stream = (options.open ?? browserStream)(`/api/jobs/${encodeURIComponent(id)}/events`);
  if (stream === null) {
    poll();
    return stop;
  }
  stream.addEventListener("status", (event) => {
    let status: JobStatus;
    try {
      status = JSON.parse(event.data) as JobStatus;
    } catch {
      return;
    }
    deliver(status);
  });
  stream.onerror = () => {
    if (stopped) return;
    // The browser would reconnect by itself; polling says more about what went wrong.
    stream?.close();
    stream = null;
    poll();
  };
  return stop;
}
