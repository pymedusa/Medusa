import { useLayoutEffect, useRef, useState } from "react";

/** Window coordinates keep grouped libraries in the normal document scroll. */
export function useLibraryViewport<T extends HTMLElement>(enabled: boolean) {
  const ref = useRef<T>(null);
  const [bounds, setBounds] = useState({ width: 0, offset: 0, mobile: false });
  useLayoutEffect(() => {
    const element = ref.current;
    if (!enabled || !element) return;
    const measure = () => {
      const rect = element.getBoundingClientRect();
      const next = {
        width: rect.width,
        offset: rect.top + window.scrollY,
        mobile: window.innerWidth <= 640,
      };
      setBounds((previous) =>
        previous.width === next.width &&
        previous.offset === next.offset &&
        previous.mobile === next.mobile
          ? previous
          : next,
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    observer.observe(document.body);
    window.addEventListener("resize", measure);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [enabled]);
  return { ref, ...bounds };
}
