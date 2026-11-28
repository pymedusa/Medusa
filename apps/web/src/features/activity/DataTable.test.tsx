import { it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DataTable } from "./DataTable";
afterEach(cleanup);
const data = [
  { id: "two", title: "Zulu" },
  { id: "one", title: "Alpha" },
];
const fields = [{ key: "title", label: "Show" }];
it("filters and sorts rows through the native table model", async () => {
  const user = userEvent.setup();
  render(<DataTable data={data} fields={fields} caption="Shows" />);
  await user.click(screen.getByRole("button", { name: "Show" }));
  expect(screen.getAllByRole("row")[1]).toHaveTextContent("Alpha");
  await user.type(screen.getByRole("searchbox", { name: "Filter shows" }), "zulu");
  expect(screen.getByRole("cell", { name: "Zulu" })).toBeVisible();
  expect(screen.queryByRole("cell", { name: "Alpha" })).not.toBeInTheDocument();
});
it("reports selected row identifiers", async () => {
  const user = userEvent.setup();
  const onSelectionChange = vi.fn();
  render(
    <DataTable
      data={data}
      fields={fields}
      caption="Shows"
      selected={{}}
      onSelectionChange={onSelectionChange}
      rowId={(row) => String(row.id)}
    />,
  );
  await user.click(screen.getByRole("checkbox", { name: "Select Alpha" }));
  expect(onSelectionChange).toHaveBeenCalledWith({ one: true });
});
it("shows every row without pagination when the original screen is unpaginated", () => {
  render(
    <DataTable
      data={Array.from({ length: 40 }, (_, id) => ({ id, title: `Episode ${id}` }))}
      fields={fields}
      caption="Episodes"
      pagination={false}
      filter={false}
    />,
  );
  expect(screen.getByText("Episode 39")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Next" })).not.toBeInTheDocument();
  expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
});
