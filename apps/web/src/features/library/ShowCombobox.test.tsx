import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ShowCombobox } from "./ShowCombobox";
import type { ShowChoiceGroup } from "./useShowCombobox";

afterEach(cleanup);
const groups: ShowChoiceGroup[] = [
  {
    title: "Favorites",
    options: [
      { value: "tvdb1", label: "Alpha" },
      { value: "tvdb2", label: "Beta" },
    ],
  },
  {
    title: "Series",
    options: [
      { value: "tvdb3", label: "Gamma" },
      { value: "tvdb4", label: "Zulu" },
    ],
  },
];
function mount(change = vi.fn()) {
  render(
    <>
      <ShowCombobox groups={groups} value="tvdb2" onChange={change} />
      <button type="button">Outside control</button>
    </>,
  );
  return change;
}
it("edits and searches within the original field, showing only matching options", async () => {
  const user = userEvent.setup();
  mount();
  const input = screen.getByRole("combobox", { name: "Select show" });
  expect(input).toHaveValue("Beta");
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  await user.click(input);
  expect(input).toHaveFocus();
  expect(input).toHaveValue("");
  expect(input).toHaveAttribute("placeholder", "Beta");
  expect(screen.getAllByRole("combobox")).toHaveLength(1);
  expect(screen.getAllByRole("option")).toHaveLength(4);
  expect(screen.getByRole("option", { name: "Beta" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("option", { name: "Beta" }).querySelector("svg")).not.toBeNull();
  await user.keyboard("ga");
  expect(input).toHaveValue("ga");
  expect(screen.getAllByRole("option")).toHaveLength(1);
  expect(screen.getByRole("option", { name: "Gamma" })).toBeInTheDocument();
  expect(document.querySelector(".show-combobox-search")).toBeNull();
});
it("keeps grouping after clearing the field and navigates Arrow/Home/End/Enter without moving focus", async () => {
  const user = userEvent.setup();
  const change = mount();
  const input = screen.getByRole("combobox", { name: "Select show" });
  await user.click(input);
  await user.clear(input);
  expect(screen.getAllByRole("group").map((group) => group.getAttribute("aria-label"))).toEqual([
    "Favorites",
    "Series",
  ]);
  expect(
    within(screen.getByRole("group", { name: "Favorites" })).getAllByRole("option"),
  ).toHaveLength(2);
  await user.keyboard("{Home}{ArrowDown}");
  expect(document.getElementById(input.getAttribute("aria-activedescendant")!)).toHaveTextContent(
    "Beta",
  );
  await user.keyboard("{End}");
  expect(document.getElementById(input.getAttribute("aria-activedescendant")!)).toHaveTextContent(
    "Zulu",
  );
  await user.keyboard("{ArrowDown}");
  expect(document.getElementById(input.getAttribute("aria-activedescendant")!)).toHaveTextContent(
    "Alpha",
  );
  await user.keyboard("{ArrowUp}");
  expect(document.getElementById(input.getAttribute("aria-activedescendant")!)).toHaveTextContent(
    "Zulu",
  );
  await user.keyboard("{Home}{ArrowDown}{ArrowDown}{Enter}");
  expect(change).toHaveBeenCalledExactlyOnceWith("tvdb3");
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  expect(input).toHaveFocus();
});
it("Escape restores the selected title without selecting a filtered match", async () => {
  const user = userEvent.setup();
  const change = mount();
  const input = screen.getByRole("combobox", { name: "Select show" });
  await user.click(input);
  await user.keyboard("Alpha{Escape}");
  expect(input).toHaveValue("Beta");
  expect(input).toHaveFocus();
  expect(input).toHaveAttribute("aria-expanded", "false");
  expect(input).not.toHaveAttribute("aria-activedescendant");
  expect(change).not.toHaveBeenCalled();
  await user.keyboard("ga");
  expect(input).toHaveValue("ga");
  expect(input).toHaveAttribute("aria-expanded", "true");
  expect(screen.getAllByRole("option")).toHaveLength(1);
  await user.keyboard("{Enter}");
  expect(change).toHaveBeenCalledExactlyOnceWith("tvdb3");
});
it("Tab and outside clicks close the list and discard an unselected query", async () => {
  const user = userEvent.setup();
  const change = mount();
  const input = screen.getByRole("combobox", { name: "Select show" });
  await user.click(input);
  await user.keyboard("Alpha");
  await user.tab();
  expect(screen.getByRole("button", { name: "Outside control" })).toHaveFocus();
  expect(input).toHaveValue("Beta");
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  await user.click(input);
  await user.keyboard("Gamma");
  await user.click(screen.getByRole("button", { name: "Outside control" }));
  expect(input).toHaveValue("Beta");
  expect(change).not.toHaveBeenCalled();
});
it("shows no-match feedback and Enter cannot select a stale result", async () => {
  const user = userEvent.setup();
  const change = mount();
  const input = screen.getByRole("combobox", { name: "Select show" });
  await user.click(input);
  await user.keyboard("Nothing here");
  expect(screen.getByRole("status")).toHaveTextContent("No shows match your search.");
  expect(screen.queryAllByRole("option")).toHaveLength(0);
  await user.keyboard("{ArrowDown}{Home}{End}{Enter}");
  expect(change).not.toHaveBeenCalled();
  expect(input).not.toHaveAttribute("aria-activedescendant");
});
it("includes all 1000 titles when opened and searches the final record", async () => {
  const user = userEvent.setup();
  const change = vi.fn();
  const large = [
    {
      title: "Series",
      options: Array.from({ length: 1000 }, (_, index) => ({
        value: `tvdb${index + 1}`,
        label: `Fixture Show ${String(index + 1).padStart(4, "0")}`,
      })),
    },
  ];
  render(<ShowCombobox groups={large} value="tvdb1" onChange={change} />);
  const input = screen.getByRole("combobox", { name: "Select show" });
  await user.click(input);
  await user.clear(input);
  expect(screen.getAllByRole("option")).toHaveLength(1000);
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  expect(screen.queryByText(/Showing.*of/)).not.toBeInTheDocument();
  await user.keyboard("{End}");
  expect(document.getElementById(input.getAttribute("aria-activedescendant")!)).toHaveTextContent(
    "Fixture Show 1000",
  );
  await user.keyboard("SHOW 1000");
  expect(screen.getAllByRole("option")).toHaveLength(1);
  await user.click(screen.getByRole("option", { name: "Fixture Show 1000" }));
  expect(change).toHaveBeenCalledExactlyOnceWith("tvdb1000");
});
it("choosing the current show closes the list without a redundant navigation", async () => {
  const user = userEvent.setup();
  const change = mount();
  await user.click(screen.getByRole("combobox", { name: "Select show" }));
  await user.click(screen.getByRole("option", { name: "Beta" }));
  expect(change).not.toHaveBeenCalled();
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
});
it("disabled and empty controls cannot open a popup", () => {
  const change = vi.fn();
  render(
    <ShowCombobox groups={[]} value="tvdb1" onChange={change} disabled placeholder="Loading..." />,
  );
  const input = screen.getByRole("combobox", { name: "Select show" });
  expect(input).toBeDisabled();
  fireEvent.keyDown(input, { key: "ArrowDown" });
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  expect(change).not.toHaveBeenCalled();
});
