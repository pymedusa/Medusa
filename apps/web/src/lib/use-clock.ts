import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { formatClock } from "./display-time";
export function useClock() {
  const layout = useQuery({
    queryKey: ["library-layout"],
    queryFn: () => api<{ dateStyle: string; timeStyle: string }>("config/layout"),
  });
  const dateStyle = layout.data?.dateStyle;
  const timeStyle = layout.data?.timeStyle;
  const [now, setNow] = useState("");
  useEffect(() => {
    const update = () => setNow(formatClock(new Date(), dateStyle, timeStyle));
    update();
    const timer = setInterval(update, 1000);
    return () => clearInterval(timer);
  }, [dateStyle, timeStyle]);
  return now;
}
