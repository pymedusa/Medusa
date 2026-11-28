import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../lib/api";
import type { HeaderAction } from "./header-menus";

export function useHeaderActions() {
  const [confirmation, setConfirmation] = useState<"checkUpdates" | "logout" | null>(null);
  const [notice, setNotice] = useState("");
  const client = useQueryClient();
  const operation = useMutation({
    mutationFn: (action: Exclude<HeaderAction, "logout">) =>
      action === "checkUpdates"
        ? api("system/operation", {
            method: "POST",
            body: JSON.stringify({ type: "CHECKFORUPDATE" }),
          })
        : api(`notifications/${action}/update`, { method: "POST" }),
    onMutate: (action) =>
      setNotice(action === "checkUpdates" ? "Checking for a new version..." : ""),
    onSuccess: async (_data, action) => {
      setNotice(action === "checkUpdates" ? "" : "Library update command sent.");
      if (action === "checkUpdates") setConfirmation(action);
      await client.invalidateQueries({ queryKey: ["configuration"] });
      await client.invalidateQueries({ queryKey: ["system"] });
    },
    onError: (error, action) =>
      setNotice(
        action === "checkUpdates" &&
          error instanceof ApiError &&
          (error.status === 304 || error.message === "Version already up to date")
          ? "You are already on the latest version"
          : error.message,
      ),
  });
  const run = (action: HeaderAction) => {
    if (action === "logout") setConfirmation(action);
    else if (!operation.isPending) operation.mutate(action);
  };
  return { run, confirmation, dismiss: () => setConfirmation(null), notice };
}
