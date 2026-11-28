import { useEffect, useState } from "react";
export interface SeasonJump {
  season: number;
  request: number;
}
function seasonFromHash(): number | null {
  const match = /^#season-(\d+)$/.exec(window.location.hash);
  return match ? Number(match[1]) : null;
}
export function useSeasonJump(slug: string) {
  const [request, setRequest] = useState<SeasonJump | null>(() => {
    const season = seasonFromHash();
    return season === null ? null : { season, request: 0 };
  });
  useEffect(() => {
    function restore() {
      const season = seasonFromHash();
      if (season !== null)
        setRequest((previous) => ({ season, request: (previous?.request ?? 0) + 1 }));
    }
    window.addEventListener("hashchange", restore);
    window.addEventListener("popstate", restore);
    return () => {
      window.removeEventListener("hashchange", restore);
      window.removeEventListener("popstate", restore);
    };
  }, [slug]);
  function jump(season: number) {
    const hash = `#season-${season}`;
    if (window.location.hash !== hash) window.history.pushState(window.history.state, "", hash);
    setRequest((previous) => ({ season, request: (previous?.request ?? 0) + 1 }));
  }
  return { request, jump };
}
