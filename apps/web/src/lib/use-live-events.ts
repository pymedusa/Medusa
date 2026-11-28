import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { webRoot } from "./api";
export function useLiveEvents() {
  const client = useQueryClient();
  const [connected, setConnected] = useState(false);
  const [notice, setNotice] = useState("");
  // Every reconnect replaces the closed socket; cleanup closes the current socket and cancels its timer.
  // oxlint-disable-next-line react-doctor/effect-needs-cleanup
  useEffect(() => {
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let disposed = false;
    let attempts = 0;
    const connect = () => {
      socket = new WebSocket(
        `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}${webRoot}/ws/ui`,
      );
      socket.onopen = () => {
        setConnected(true);
        attempts = 0;
        void client.invalidateQueries();
      };
      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data) as {
            event: string;
            data?: { title?: string; body?: string };
          };
          if (message.event === "notification")
            setNotice([message.data?.title, message.data?.body].filter(Boolean).join(": "));
          // Refresh mounted queries and the DB query collection from authoritative data.
          // Invalidating rather than merging partial event payloads preserves server filters.
          void client.invalidateQueries();
        } catch {
          /* Ignore messages that do not use Medusa's event envelope. */
        }
      };
      socket.onclose = () => {
        setConnected(false);
        if (!disposed) timer = setTimeout(connect, Math.min(1000 * 2 ** attempts++, 30_000));
      };
    };
    connect();
    return () => {
      disposed = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, [client]);
  return { connected, notice };
}
