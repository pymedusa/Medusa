import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ShowPoster } from "./ShowPoster";
vi.mock("../../lib/api", () => ({ webRoot: "" }));
afterEach(cleanup);
it("uses the original wide banner placeholder and title when a genuine banner is unavailable", () => {
  const rendered = render(<ShowPoster slug="tvdb123" title="Example Show" type="banner" />);
  const image = rendered.container.querySelector("img")!;
  expect(image).toHaveAttribute("width", "350");
  expect(image).toHaveAttribute("height", "65");
  fireEvent.error(image);
  expect(screen.getByText("Example Show")).toBeInTheDocument();
  expect(rendered.container.querySelector(".banner-placeholder img")).toHaveAttribute(
    "src",
    "/images/banner.png",
  );
  expect(rendered.container.querySelector('img[src$=".poster.jpg"]')).not.toBeInTheDocument();
});
it("retries a different image when a recycled view changes its show or artwork type", () => {
  const rendered = render(<ShowPoster slug="tvdb123" title="Example Show" type="banner" />);
  fireEvent.error(rendered.container.querySelector("img")!);
  rendered.rerender(<ShowPoster slug="tvdb123" title="Example Show" type="poster" />);
  expect(rendered.container.querySelector("img")).toHaveAttribute(
    "src",
    "/cache/images/tvdb/123.poster.jpg",
  );
  fireEvent.error(rendered.container.querySelector("img")!);
  expect(screen.getByText("E")).toBeInTheDocument();
  rendered.rerender(<ShowPoster slug="tvdb456" title="Another Show" type="poster" />);
  expect(rendered.container.querySelector("img")).toHaveAttribute(
    "src",
    "/cache/images/tvdb/456.poster.jpg",
  );
});
