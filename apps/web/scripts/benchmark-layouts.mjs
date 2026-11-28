// Evaluate in the isolated benchmark homepage. Uses the same layout order and
// settling rule as the pre-virtualization run; does not wait for image decoding.
(async () => {
  const select = document.querySelector('select[aria-label="Layout"]');
  if (!select) throw new Error("Open the benchmark homepage first");
  const original = select.value;
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set;
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const switchLayout = async (layout) => {
    const start = performance.now();
    setter.call(select, layout);
    select.dispatchEvent(new Event("change", { bubbles: true }));
    await new Promise((resolve, reject) => {
      const check = () => {
        const ready =
          layout === "poster"
            ? document.querySelector(".legacy-poster-grid .legacy-show-poster")
            : document.querySelector(`.legacy-library-table.layout-${layout} tbody td a`);
        if (ready) requestAnimationFrame(() => requestAnimationFrame(resolve));
        else if (performance.now() - start > 15000) reject(new Error("Layout did not settle"));
        else setTimeout(check, 5);
      };
      check();
    });
    return Math.round(performance.now() - start);
  };
  const trials = [];
  window.scrollTo(0, 0);
  await switchLayout("poster");
  await pause(300);
  try {
    for (let trial = 0; trial < 3; trial++) {
      for (const layout of ["banner", "small", "simple", "poster"]) {
        const ms = await switchLayout(layout);
        trials.push({ layout, ms, nodes: document.querySelectorAll("*").length });
        await pause(250);
      }
    }
    return {
      userAgent: navigator.userAgent,
      viewport: { width: innerWidth, height: innerHeight, devicePixelRatio },
      trials,
      method:
        "Event dispatch until matching layout DOM plus two animation frames; image decode not awaited",
    };
  } finally {
    await switchLayout(original);
  }
})();
