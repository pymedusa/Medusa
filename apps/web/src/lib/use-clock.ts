import { useEffect, useState } from "react";
import { useDatePreferences } from "./use-date-preferences";
import { absoluteDisplayDate } from "./display-time";
export function useClock() {
  const { dateStyle, timeStyle, trimZero } = useDatePreferences();
  const [now, setNow] = useState("");
  useEffect(() => {
    const update = () =>
      setNow(
        absoluteDisplayDate(
          new Date(),
          { dateStyle: dateStyle ?? "%x", timeStyle, trimZero },
          { seconds: true },
        ),
      );
    update();
    const timer = setInterval(update, 1000);
    return () => clearInterval(timer);
  }, [dateStyle, timeStyle, trimZero]);
  return now;
}
