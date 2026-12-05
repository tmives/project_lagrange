// How the requests for one server-computed result follow each other.
//
// A result is asked for again whenever its inputs change. Two ways of
// dealing with a request that is overtaken by a newer one:
//
// - settle: for edits. Wait until the inputs have been still for a moment,
//   and abort a request in flight when they change: only the result of the
//   inputs as they ended up is wanted.
// - follow: for inputs that keep changing while their result is watched (a
//   ball being dragged). A request starts at once and is let finish; while it
//   runs only the newest inputs wait, and they start when it lands. Results
//   arrive in order, each at most one request behind the inputs, however
//   long a request takes.
//
// Requests for different results run side by side, and on the server each
// takes time from the others. Results that take turns in a lane ask for one
// thing at a time between them, and leave the rest of the server to a result
// that matters more.
//
// No React and no store: the outcome goes to a sink.

export type Task<T> = (signal: AbortSignal) => Promise<T>;

/** Where a channel reports. `more`: another request follows, so this is not yet the result of the present inputs. */
export interface ResultSink<T> {
  loading: () => void;
  ready: (data: T, more: boolean) => void;
  failed: (message: string, more: boolean) => void;
}

export const DEBOUNCE_MS = 80;

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/** Tasks that take turns: one runs at a time, in the order they were given. */
export class Lane {
  private last: Promise<void> = Promise.resolve();

  /** `task`, started once every task given before it has ended. An aborted task is not started. */
  inTurn<T>(task: Task<T>): Task<T> {
    return (signal) => {
      const result = this.last.then(() => {
        if (signal.aborted) throw new DOMException("The request was withdrawn before its turn.", "AbortError");
        return task(signal);
      });
      this.last = result.then(
        () => undefined,
        () => undefined,
      );
      return result;
    };
  }
}

export class RequestChannel<T> {
  private timer: ReturnType<typeof setTimeout> | null = null;
  /** The request that is settling or in flight. */
  private current: AbortController | null = null;
  /** The newest task asked for while another was in flight. */
  private waiting: Task<T> | null = null;

  constructor(
    private readonly sink: ResultSink<T>,
    private readonly debounce_ms: number = DEBOUNCE_MS,
  ) {}

  /** Ask for `task` once the inputs are still. Returns what withdraws the request. */
  settle(task: Task<T>): () => void {
    this.clear();
    this.sink.loading();
    const controller = new AbortController();
    this.current = controller;
    this.timer = setTimeout(() => {
      this.timer = null;
      this.start(task, controller);
    }, this.debounce_ms);
    return () => {
      if (this.current === controller) this.clear();
    };
  }

  /**
   * Ask for `task` now, or as soon as the request in flight has landed.
   * Returns what withdraws the request while it waits; once started it finishes.
   */
  follow(task: Task<T>): () => void {
    this.sink.loading();
    // A request that is still settling has not been sent: this one replaces it.
    if (this.timer !== null) this.clear();
    if (this.current) {
      this.waiting = task;
    } else {
      this.current = new AbortController();
      this.start(task, this.current);
    }
    return () => {
      if (this.waiting === task) this.waiting = null;
    };
  }

  /** Abort the request in flight and forget the one waiting. Reports nothing. */
  clear(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
    this.current?.abort();
    this.current = null;
    this.waiting = null;
  }

  private start(task: Task<T>, controller: AbortController): void {
    const landed = (report: (more: boolean) => void) => {
      // Aborted, or replaced by a request that settles: nothing to report.
      if (this.current !== controller) return;
      const next = this.waiting;
      this.waiting = null;
      // The channel stays taken while the sink is told, so that a request made from there waits its turn.
      const reserved = next ? new AbortController() : null;
      this.current = reserved;
      report(next !== null);
      if (!next || !reserved || this.current !== reserved) return;
      const newest = this.waiting ?? next;
      this.waiting = null;
      this.start(newest, reserved);
    };
    task(controller.signal).then(
      (data) => landed((more) => this.sink.ready(data, more)),
      (error: unknown) => landed((more) => this.sink.failed(messageOf(error), more)),
    );
  }
}
