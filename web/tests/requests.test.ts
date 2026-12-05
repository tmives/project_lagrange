import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DEBOUNCE_MS, Lane, RequestChannel, type Task } from "../src/state/requests";

/** A request whose answer the test gives. */
interface Pending {
  task: Task<string>;
  started: boolean;
  signal: AbortSignal | null;
  land: (value: string) => void;
  fail: (message: string) => void;
}

function pending(): Pending {
  let land!: (value: string) => void;
  let fail!: (message: string) => void;
  const answer = new Promise<string>((resolve, reject) => {
    land = resolve;
    fail = (message) => reject(new Error(message));
  });
  const request: Pending = {
    started: false,
    signal: null,
    land,
    fail,
    task: (signal) => {
      request.started = true;
      request.signal = signal;
      return answer;
    },
  };
  return request;
}

/** Lets the promise callbacks that are due run. */
const settled = async () => {
  for (let k = 0; k < 5; k += 1) await Promise.resolve();
};

function recorder() {
  const events: string[] = [];
  const channel = new RequestChannel<string>({
    loading: () => events.push("loading"),
    ready: (data, more) => events.push(`ready ${data}${more ? " +" : ""}`),
    failed: (message, more) => events.push(`failed ${message}${more ? " +" : ""}`),
  });
  return { channel, events };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("a request that waits for the inputs to settle", () => {
  it("starts once the inputs have been still, and reports its result", async () => {
    const { channel, events } = recorder();
    const request = pending();
    channel.settle(request.task);
    expect(events).toEqual(["loading"]);
    vi.advanceTimersByTime(DEBOUNCE_MS - 1);
    expect(request.started).toBe(false);
    vi.advanceTimersByTime(1);
    expect(request.started).toBe(true);
    request.land("a");
    await settled();
    expect(events).toEqual(["loading", "ready a"]);
  });

  it("is dropped by a newer one before it starts, and aborted by one after", async () => {
    const { channel, events } = recorder();
    const first = pending();
    const second = pending();
    const third = pending();
    channel.settle(first.task);
    vi.advanceTimersByTime(DEBOUNCE_MS / 2);
    channel.settle(second.task);
    vi.advanceTimersByTime(DEBOUNCE_MS);
    expect(first.started).toBe(false);
    expect(second.started).toBe(true);

    channel.settle(third.task);
    expect(second.signal?.aborted).toBe(true);
    vi.advanceTimersByTime(DEBOUNCE_MS);
    second.land("stale");
    third.land("c");
    await settled();
    expect(events).toEqual(["loading", "loading", "loading", "ready c"]);
  });

  it("is withdrawn by what asking for it returned, unless a newer one has taken its place", async () => {
    const { channel, events } = recorder();
    const first = pending();
    const second = pending();
    const withdrawFirst = channel.settle(first.task);
    channel.settle(second.task);
    withdrawFirst();
    vi.advanceTimersByTime(DEBOUNCE_MS);
    expect(second.started).toBe(true);
    expect(second.signal?.aborted).toBe(false);

    const third = pending();
    const withdrawThird = channel.settle(third.task);
    withdrawThird();
    vi.advanceTimersByTime(DEBOUNCE_MS);
    expect(third.started).toBe(false);
    second.land("late");
    await settled();
    expect(events).toEqual(["loading", "loading", "loading"]);
  });

  it("reports why it failed", async () => {
    const { channel, events } = recorder();
    const request = pending();
    channel.settle(request.task);
    vi.advanceTimersByTime(DEBOUNCE_MS);
    request.fail("no field here");
    await settled();
    expect(events).toEqual(["loading", "failed no field here"]);
  });
});

describe("requests that follow inputs which keep changing", () => {
  it("start at once, one at a time, and only the newest waits", async () => {
    const { channel, events } = recorder();
    const requests = [pending(), pending(), pending(), pending()];
    channel.follow(requests[0]!.task);
    expect(requests[0]!.started).toBe(true);

    // Three more while the first is in flight: the last of them is the one that follows.
    channel.follow(requests[1]!.task);
    channel.follow(requests[2]!.task);
    channel.follow(requests[3]!.task);
    expect(requests.slice(1).map((r) => r.started)).toEqual([false, false, false]);
    expect(requests[0]!.signal?.aborted).toBe(false);

    requests[0]!.land("a");
    await settled();
    expect(requests.map((r) => r.started)).toEqual([true, false, false, true]);
    // The first result is shown, and marked as not yet that of the inputs as they are.
    expect(events).toEqual(["loading", "loading", "loading", "loading", "ready a +"]);

    requests[3]!.land("d");
    await settled();
    expect(events.at(-1)).toBe("ready d");
    expect(requests[1]!.started).toBe(false);
  });

  it("keep results in the order of their requests, however long each takes", async () => {
    const { channel, events } = recorder();
    const slow = pending();
    const quick = pending();
    channel.follow(slow.task);
    channel.follow(quick.task);
    quick.land("quick");
    await settled();
    expect(quick.started).toBe(false);
    slow.land("slow");
    await settled();
    await settled();
    expect(events.filter((e) => e.startsWith("ready"))).toEqual(["ready slow +", "ready quick"]);
  });

  it("go on after a failure, which is not shown as the outcome while another request follows", async () => {
    const { channel, events } = recorder();
    const first = pending();
    const second = pending();
    channel.follow(first.task);
    channel.follow(second.task);
    first.fail("lost");
    await settled();
    expect(events.at(-1)).toBe("failed lost +");
    expect(second.started).toBe(true);
    second.fail("lost again");
    await settled();
    expect(events.at(-1)).toBe("failed lost again");
  });

  it("can be withdrawn while they wait, not once they are in flight", async () => {
    const { channel, events } = recorder();
    const first = pending();
    const second = pending();
    const withdrawFirst = channel.follow(first.task);
    const withdrawSecond = channel.follow(second.task);
    withdrawSecond();
    withdrawFirst();
    first.land("a");
    await settled();
    expect(events.at(-1)).toBe("ready a");
    expect(second.started).toBe(false);
  });

  it("take a request made while a result is being reported as the next one", async () => {
    const next = pending();
    const waiting = pending();
    const events: string[] = [];
    const channel: RequestChannel<string> = new RequestChannel<string>({
      loading: () => undefined,
      ready: (data) => {
        events.push(data);
        // What a result does to the store can ask for the result again.
        if (data === "a") channel.follow(next.task);
      },
      failed: () => undefined,
    });
    const first = pending();
    channel.follow(first.task);
    channel.follow(waiting.task);
    first.land("a");
    await settled();
    expect(waiting.started).toBe(false);
    expect(next.started).toBe(true);
    next.land("b");
    await settled();
    expect(events).toEqual(["a", "b"]);
  });

  it("are aborted and forgotten when the channel is cleared", async () => {
    const { channel, events } = recorder();
    const first = pending();
    const second = pending();
    channel.follow(first.task);
    channel.follow(second.task);
    channel.clear();
    expect(first.signal?.aborted).toBe(true);
    first.land("a");
    await settled();
    expect(second.started).toBe(false);
    expect(events).toEqual(["loading", "loading"]);

    // The channel is free again.
    const third = pending();
    channel.follow(third.task);
    expect(third.started).toBe(true);
  });

  it("give way to a request that settles, and take over from one", async () => {
    const { channel, events } = recorder();
    const followed = pending();
    const settling = pending();
    channel.follow(followed.task);
    channel.settle(settling.task);
    expect(followed.signal?.aborted).toBe(true);

    // A request that has not been sent yet is replaced by one that follows.
    const next = pending();
    channel.follow(next.task);
    vi.advanceTimersByTime(DEBOUNCE_MS);
    expect(settling.started).toBe(false);
    expect(next.started).toBe(true);
    followed.land("old");
    next.land("new");
    await settled();
    expect(events.filter((e) => e.startsWith("ready"))).toEqual(["ready new"]);
  });
});

describe("tasks that take turns in a lane", () => {
  const signal = () => new AbortController().signal;

  it("run one at a time, in the order they were given", async () => {
    const lane = new Lane();
    const first = pending();
    const second = pending();
    const results: string[] = [];
    void lane.inTurn(first.task)(signal()).then((value) => results.push(value));
    void lane.inTurn(second.task)(signal()).then((value) => results.push(value));
    await settled();
    expect([first.started, second.started]).toEqual([true, false]);
    first.land("a");
    await settled();
    expect(second.started).toBe(true);
    second.land("b");
    await settled();
    expect(results).toEqual(["a", "b"]);
  });

  it("do not hold up the lane by failing", async () => {
    const lane = new Lane();
    const first = pending();
    const second = pending();
    const failure = lane.inTurn(first.task)(signal()).catch((error: Error) => error.message);
    void lane.inTurn(second.task)(signal());
    first.fail("broken");
    expect(await failure).toBe("broken");
    await settled();
    expect(second.started).toBe(true);
  });

  it("are not started if they were aborted before their turn", async () => {
    const lane = new Lane();
    const first = pending();
    const second = pending();
    const third = pending();
    const controller = new AbortController();
    void lane.inTurn(first.task)(signal());
    const skipped = lane.inTurn(second.task)(controller.signal).catch((error: Error) => error.name);
    void lane.inTurn(third.task)(signal());
    controller.abort();
    first.land("a");
    expect(await skipped).toBe("AbortError");
    await settled();
    expect(second.started).toBe(false);
    expect(third.started).toBe(true);
  });
});
