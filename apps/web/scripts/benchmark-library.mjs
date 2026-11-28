// Evaluate this entire expression in the isolated benchmark page's browser console.
// It measures real React commits plus two animation frames, without throttling.
(async () => {
  const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const cards = () => [...document.querySelectorAll(".legacy-show-poster")];
  const rows = () => [...document.querySelectorAll(".legacy-library-table tbody tr[data-index]")];
  const total = () =>
    [...document.querySelectorAll("[data-library-show-count]")].reduce(
      (sum, element) => sum + Number(element.dataset.libraryShowCount),
      0,
    );
  const control = (label) => document.querySelector(`[aria-label="${label}"]`);
  const setValue = (element, value) => {
    const prototype =
      element instanceof HTMLSelectElement
        ? HTMLSelectElement.prototype
        : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(prototype, "value").set.call(element, value);
    element.dispatchEvent(
      new Event(element instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }),
    );
  };
  const measure = async (action, ready) => {
    const start = performance.now();
    action();
    while (!ready()) {
      if (performance.now() - start > 15000) throw new Error("Benchmark UI did not settle");
      await frame();
    }
    await frame();
    await frame();
    return Math.round((performance.now() - start) * 10) / 10;
  };
  const repeated = async (fn) => {
    const samples = [];
    for (let i = 0; i < 5; i++) {
      samples.push(await fn());
      await pause(300);
    }
    return { samples, median: [...samples].sort((a, b) => a - b)[2] };
  };
  if (
    !location.hostname.match(/^(127\.0\.0\.1|localhost)$/) &&
    !document.title.includes("Medusa")
  ) {
    throw new Error("Run on the isolated Medusa benchmark only");
  }
  if (!cards().length) throw new Error("Start with the benchmark library in Poster layout");
  const showCount = total();
  if (showCount < 1000) throw new Error("Expected the isolated 1000-show benchmark library");
  const resources = performance
    .getEntriesByType("resource")
    .filter((entry) => entry.name.includes("/api/v2/"));
  const result = {
    userAgent: navigator.userAgent,
    viewport: { width: innerWidth, height: innerHeight, devicePixelRatio },
    shows: showCount,
    initial: {
      paint: performance
        .getEntriesByType("paint")
        .map((entry) => ({ name: entry.name, ms: entry.startTime })),
      navigation: performance.getEntriesByType("navigation").map((entry) => ({
        domContentLoaded: entry.domContentLoadedEventEnd,
        load: entry.loadEventEnd,
      })),
      api: resources.map((entry) => ({
        path: new URL(entry.name).pathname + new URL(entry.name).search,
        ms: entry.duration,
        bytes: entry.decodedBodySize,
      })),
      domElements: document.querySelectorAll("*").length,
      heapBytes: performance.memory?.usedJSHeapSize,
      mountedCards: cards().length,
    },
  };
  const filter = cards()[0].querySelector(".show-title").textContent;
  result.filterTerm = filter;
  const clearSamples = [];
  result.filter = await repeated(async () => {
    const ms = await measure(
      () => setValue(control("Filter Show Name"), filter),
      () =>
        total() < showCount &&
        cards().length > 0 &&
        cards().every((card) => card.querySelector(".show-title").textContent.includes(filter)),
    );
    result.filteredShows = total();
    clearSamples.push(
      await measure(
        () => setValue(control("Filter Show Name"), ""),
        () => total() === showCount && cards().length > 0,
      ),
    );
    return ms;
  });
  result.clearFilter = {
    samples: clearSamples,
    median: [...clearSamples].sort((a, b) => a - b)[2],
  };
  result.sort = await repeated(async () => {
    const previous = cards()[0].textContent;
    const direction = control("Sort direction").value === "ascending" ? "descending" : "ascending";
    return measure(
      () => setValue(control("Sort direction"), direction),
      () => cards()[0].textContent !== previous,
    );
  });
  const intervals = [];
  const longTasks = [];
  const observer = new PerformanceObserver((list) =>
    longTasks.push(...list.getEntries().map((entry) => entry.duration)),
  );
  observer.observe({ type: "longtask" });
  let previous = await frame();
  for (let i = 0; i < 120; i++) {
    window.scrollBy(0, 80);
    const current = await frame();
    intervals.push(current - previous);
    previous = current;
  }
  observer.disconnect();
  window.scrollTo(0, 0);
  await pause(100);
  const ordered = [...intervals].sort((a, b) => a - b);
  result.scroll = {
    frames: intervals.length,
    medianMs: ordered[60],
    p95Ms: ordered[114],
    maxMs: ordered.at(-1),
    framesOver34Ms: intervals.filter((ms) => ms > 34).length,
    longTasksMs: longTasks,
  };
  result.switchToTableMs = await measure(
    () => setValue(control("Layout"), "simple"),
    () => total() === showCount && rows().length > 0,
  );
  await pause(500);
  result.tableDomElements = document.querySelectorAll("*").length;
  result.mountedTableRows = rows().length;
  result.tableSort = await repeated(async () => {
    const first = rows()[0].textContent;
    const button = [...document.querySelectorAll(".legacy-library-table th button")].find(
      (element) => element.textContent === "Show",
    );
    return measure(
      () => button.click(),
      () => rows()[0].textContent !== first,
    );
  });
  result.switchToPosterMs = await measure(
    () => setValue(control("Layout"), "poster"),
    () => total() === showCount && cards().length > 0,
  );
  setValue(control("Sort direction"), "ascending");
  window.medusaBenchmarkResult = result;
  return result;
})();
