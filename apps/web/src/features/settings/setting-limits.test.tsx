import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ConfigurationForm } from "./ConfigurationForm";
import { changedPatch, fields, initialValues, setPath } from "./configuration";

afterEach(cleanup);
it.each([
  ["search.general.propersSearchDays", -3, 2, 7],
  ["search.general.propersSearchDays", 8, 2, 7],
  ["clients.rss.max_items", 501, 1, 500],
  ["showUpdateHour", 24, 0, 23],
  ["layout.fanartBackgroundOpacity", 1.1, 0.1, 1],
  ["logs.size", 0.1, 0.5, undefined],
] as const)(
  "rejects invalid %s value %s even when native browser validation is bypassed",
  async (path, invalid, min, max) => {
    const spec = fields.find((item) => item.path === path)!;
    const data = {
      search: { general: { downloadPropers: true } },
      clients: {
        nzb: { enabled: true, method: "rss" },
        torrents: { enabled: true, method: "rss" },
      },
      layout: { fanartBackground: true },
    };
    setPath(data, path, min);
    const save = vi.fn();
    const client = new QueryClient();
    render(
      <QueryClientProvider client={client}>
        <ConfigurationForm specs={[spec]} data={data} onSave={save} />
      </QueryClientProvider>,
    );
    const input = screen.getByRole("spinbutton");
    expect(input).toHaveAttribute("min", String(min));
    if (max !== undefined) expect(input).toHaveAttribute("max", String(max));
    fireEvent.change(input, { target: { value: String(invalid) } });
    fireEvent.submit(screen.getByRole("form"));
    expect(await screen.findByRole("alert")).toHaveTextContent(/must be at (least|most)/);
    expect(save).not.toHaveBeenCalled();
  },
);
it("uses API-provided scheduler minimums for both input constraints and submit validation", () => {
  const spec = fields.find((item) => item.path === "search.general.dailySearchFrequency")!;
  const data = { search: { general: { dailySearchFrequency: 40, minDailySearchFrequency: 25 } } };
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <ConfigurationForm specs={[spec]} data={data} />
    </QueryClientProvider>,
  );
  expect(screen.getByRole("spinbutton")).toHaveAttribute("min", "25");
  const initial = initialValues([spec], data);
  expect(() =>
    changedPatch(
      [spec],
      { fields: { search__general__dailySearchFrequency: "24" } },
      initial,
      data,
    ),
  ).toThrow("at least 25");
  expect(
    changedPatch(
      [spec],
      { fields: { search__general__dailySearchFrequency: "25" } },
      initial,
      data,
    ),
  ).toEqual({ search: { general: { dailySearchFrequency: 25 } } });
});
