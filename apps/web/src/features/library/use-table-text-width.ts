import { useEffect, useMemo, useState } from "react";

/** Measure the whole collection, never just the rows currently mounted by the virtualizer. */
export function useTableTextWidth() {
  const [fontReady, setFontReady] = useState(false);
  useEffect(() => {
    let active = true;
    void document.fonts?.load('13px "Open Sans"').then(
      () => {
        if (active) setFontReady(true);
      },
      () => {
        /* Match the browser's Arial fallback when the web font is unavailable. */
      },
    );
    return () => {
      active = false;
    };
  }, []);
  return useMemo(() => {
    const context =
      typeof CanvasRenderingContext2D === "undefined"
        ? null
        : document.createElement("canvas").getContext("2d");
    const font = fontReady ? '"Open Sans", Arial, sans-serif' : "Arial, sans-serif";
    const boldContext =
      typeof CanvasRenderingContext2D === "undefined"
        ? null
        : document.createElement("canvas").getContext("2d");
    if (context) context.font = `13px ${font}`;
    if (boldContext) boldContext.font = `bold 13px ${font}`;
    return (value: string, bold = false) => {
      const measurement = bold ? boldContext : context;
      return measurement ? Math.ceil(measurement.measureText(value).width) : value.length * 8;
    };
  }, [fontReady]);
}
