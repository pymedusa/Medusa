// Evaluate on the isolated benchmark Poster library. This deliberately disables
// lazy loading for mounted images only. Windowed libraries deliberately do not
// mount the entire catalogue; this measures the viewport and its overscan buffer.
(async () => {
  const cards = [...document.querySelectorAll(".legacy-show-poster")];
  const catalogueSize = [...document.querySelectorAll("[data-library-show-count]")].reduce(
    (sum, element) => sum + Number(element.dataset.libraryShowCount),
    0,
  );
  if (catalogueSize < 1000 || !cards.length)
    throw new Error("Expected the isolated 1000-show benchmark in Poster layout");
  const images = [...document.querySelectorAll("img.show-poster")];
  const loadedBefore = images.filter((image) => image.complete && image.naturalWidth).length;
  const frames = [];
  const longTasks = [];
  let running = true;
  let previous;
  const sample = (time) => {
    if (previous !== undefined) frames.push(time - previous);
    previous = time;
    if (running) requestAnimationFrame(sample);
  };
  requestAnimationFrame(sample);
  const observer = new PerformanceObserver((list) =>
    longTasks.push(...list.getEntries().map((entry) => entry.duration)),
  );
  observer.observe({ type: "longtask" });
  const start = performance.now();
  let timer;
  try {
    await Promise.race([
      Promise.all(
        images.map((image) => {
          image.loading = "eager";
          return image.decode();
        }),
      ),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("Image decode timed out")), 60000);
      }),
    ]);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const result = {
      catalogueSize,
      scope: "mounted viewport and overscan images",
      images: images.length,
      loadedBefore,
      loadAndDecodeMs: performance.now() - start,
      loadedAfter: images.filter((image) => image.complete && image.naturalWidth).length,
      // An RGBA pixel-count estimate, NOT measured browser/GPU resident memory.
      decodedPixelBytesEstimate: images.reduce(
        (sum, image) => sum + image.naturalWidth * image.naturalHeight * 4,
        0,
      ),
      frameIntervalsOver34Ms: frames.filter((ms) => ms > 34).length,
      frameSamples: frames.length,
      maximumFrameMs: Math.max(...frames),
      longTasksMs: longTasks,
    };
    window.medusaImageBenchmarkResult = result;
    return result;
  } finally {
    running = false;
    clearTimeout(timer);
    observer.disconnect();
  }
})();
