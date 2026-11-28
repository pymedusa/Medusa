import { createElement, type ReactNode } from "react";
import { act, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, test, vi } from "vitest";
import { useLiveEvents } from "./use-live-events";

class FakeSocket {
  static instances: FakeSocket[] = [];
  onopen?: () => void;
  onclose?: () => void;
  onmessage?: (event: { data: string }) => void;
  closed = false;

  constructor(readonly url: string) {
    FakeSocket.instances.push(this);
  }

  close() {
    this.closed = true;
    this.onclose?.();
  }
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("reconnect refreshes authoritative queries after a server backpressure disconnect", async () => {
  vi.useFakeTimers();
  FakeSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeSocket);
  const client = new QueryClient();
  const invalidation = vi.spyOn(client, "invalidateQueries");
  client.setQueryData(["snapshot"], { version: 1 });
  const view = renderHook(() => useLiveEvents(), {
    wrapper: ({ children }: { children: ReactNode }) =>
      createElement(QueryClientProvider, { client }, children),
  });
  const first = FakeSocket.instances[0]!;
  await act(async () => first.onopen?.());
  expect(view.result.current.connected).toBe(true);
  expect(invalidation).toHaveBeenCalledTimes(1);
  client.setQueryData(["snapshot"], { version: 2 });
  expect(client.getQueryState(["snapshot"])?.isInvalidated).toBe(false);

  act(() => first.close());
  expect(view.result.current.connected).toBe(false);
  act(() => vi.advanceTimersByTime(1000));
  expect(FakeSocket.instances).toHaveLength(2);
  const second = FakeSocket.instances[1]!;
  await act(async () => second.onopen?.());
  expect(view.result.current.connected).toBe(true);
  expect(invalidation).toHaveBeenCalledTimes(2);
  expect(client.getQueryState(["snapshot"])?.isInvalidated).toBe(true);
  expect(second.url).toContain("/ws/ui");

  view.unmount();
  expect(second.closed).toBe(true);
  act(() => vi.advanceTimersByTime(30_000));
  expect(FakeSocket.instances).toHaveLength(2);
  client.clear();
});
