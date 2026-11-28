import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { api } from "../../lib/api";
import { ThemeSelect } from "./ThemeSelect";
import { SettingSelect } from "./SettingSelect";
import { SettingControl } from "./SettingControl";
import { SettingChoiceInput } from "./SettingChoiceInput";
import { CustomLogsControl } from "./CustomLogsControl";
import { RootDirectoryControl } from "./RootDirectoryControl";
import { DefaultQualityControl } from "./DefaultQualityControl";
vi.mock("../../lib/api", () => ({ api: vi.fn(), webRequest: vi.fn() }));
afterEach(() => {
  cleanup();
  delete document.documentElement.dataset.theme;
});
beforeEach(() => vi.resetAllMocks());
function mount(element: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
  return client;
}
it("theme selection applies the saved theme only after success and disables duplicate saves", async () => {
  let resolve!: (value: unknown) => void;
  vi.mocked(api).mockReturnValue(
    new Promise((done) => {
      resolve = done;
    }),
  );
  const change = vi.fn();
  document.documentElement.dataset.theme = "dark";
  mount(<ThemeSelect id="theme" value="dark" onChange={change} />);
  fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "light" } });
  expect(await screen.findByText("Saving theme…")).toBeInTheDocument();
  expect(screen.getByLabelText("Theme")).toBeDisabled();
  expect(document.documentElement.dataset.theme).toBe("dark");
  resolve({});
  await waitFor(() => expect(change).toHaveBeenCalledWith("light"));
  expect(document.documentElement.dataset.theme).toBe("light");
  expect(api).toHaveBeenCalledWith("config/main", {
    method: "PATCH",
    body: JSON.stringify({ layout: { themeName: "light" } }),
  });
});
it("failed theme saves leave the active theme and form value unchanged", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Theme save denied"));
  const change = vi.fn();
  document.documentElement.dataset.theme = "dark";
  mount(<ThemeSelect id="theme" value="dark" onChange={change} />);
  fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "light" } });
  expect(await screen.findByRole("alert")).toHaveTextContent("Theme save denied");
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(change).not.toHaveBeenCalled();
});
it("selects preserve an unknown value and report changes and blur accessibly", () => {
  const change = vi.fn(),
    blur = vi.fn();
  render(
    <SettingSelect
      id="fixture"
      label="Fixture"
      value="old"
      onChange={change}
      onBlur={blur}
      options={[{ value: "new", label: "New" }]}
      loading
    />,
  );
  const select = screen.getByLabelText("Fixture");
  expect(select).toHaveValue("old");
  expect(select).toHaveAttribute("aria-busy", "true");
  fireEvent.change(select, { target: { value: "new" } });
  fireEvent.blur(select);
  expect(change).toHaveBeenCalledWith("new");
  expect(blur).toHaveBeenCalledOnce();
});
it("setting labels and help text are associated with the actual input", () => {
  const change = vi.fn();
  render(
    <SettingControl
      spec={{
        path: "fixture",
        type: "string",
        section: "general",
        group: "Fixture",
        label: "Setting label",
        hint: "Helpful explanation",
      }}
      value="original"
      onChange={change}
      onBlur={vi.fn()}
    />,
  );
  const input = screen.getByLabelText("Setting label");
  expect(input).toHaveAccessibleDescription("Helpful explanation");
  fireEvent.change(input, { target: { value: "draft" } });
  expect(change).toHaveBeenCalledWith("draft");
});
it("dynamic choices populate from the cached API response without changing the current value", async () => {
  vi.mocked(api).mockResolvedValue({
    indexers: { indexers: { tvmaze: { id: 3, name: "TVmaze" } } },
  });
  const change = vi.fn();
  mount(
    <SettingChoiceInput
      id="indexer"
      spec={{
        path: "indexerDefault",
        type: "integer",
        section: "general",
        group: "Fixture",
        label: "Indexer",
        hint: "",
      }}
      value="999"
      onChange={change}
      onBlur={vi.fn()}
    />,
  );
  expect(screen.getByLabelText("Indexer")).toHaveAttribute("aria-busy", "true");
  await screen.findByRole("option", { name: "TVmaze" });
  expect(screen.getByLabelText("Indexer")).toHaveValue("999");
  expect(change).not.toHaveBeenCalled();
  expect(api).toHaveBeenCalledExactlyOnceWith("config");
});
it("custom logs report an empty configuration without a fake editable JSON field", () => {
  render(<CustomLogsControl id="logs" value="{}" onChange={vi.fn()} />);
  expect(screen.getByRole("group", { name: "Custom log levels" })).toHaveTextContent(
    "No custom log messages available.",
  );
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
});
it("root directory additions trim whitespace, reject duplicates, and keep the default index", () => {
  const change = vi.fn();
  mount(<RootDirectoryControl id="roots" value={"0\n/tv"} onChange={change} />);
  const input = screen.getByRole("textbox", { name: "Folder path" });
  fireEvent.change(input, { target: { value: " /tv " } });
  expect(screen.getByRole("button", { name: "Add" })).toBeDisabled();
  fireEvent.change(input, { target: { value: " /more-tv " } });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  expect(change).toHaveBeenCalledWith("0\n/tv\n/more-tv");
  expect(input).toHaveValue("");
});
it("quality constants errors preserve the existing custom bitmask", async () => {
  vi.mocked(api).mockRejectedValue(new Error("Quality constants unavailable"));
  const change = vi.fn();
  mount(<DefaultQualityControl id="quality" value="262145" onChange={change} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Quality constants unavailable");
  expect(screen.getByLabelText("Default quality")).toHaveValue("262145");
  expect(change).not.toHaveBeenCalled();
});
