import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Button } from "./Button";
import { Field } from "./Field";
import { Input } from "./Input";
import { Select } from "./Select";
import { Textarea } from "./Textarea";
import { RouteError } from "./RouteError";
import { FanartBackground } from "./FanartBackground";

afterEach(cleanup);
it("buttons do not submit forms by default, preserve variants, and honor disabled", async () => {
  const click = vi.fn();
  const submit = vi.fn((event) => event.preventDefault());
  const user = userEvent.setup();
  const { rerender } = render(
    <form onSubmit={submit}>
      <Button variant="danger" className="custom" onClick={click}>
        Delete
      </Button>
    </form>,
  );
  const button = screen.getByRole("button", { name: "Delete" });
  expect(button).toHaveClass("button", "danger", "custom");
  await user.click(button);
  expect(click).toHaveBeenCalledOnce();
  expect(submit).not.toHaveBeenCalled();
  rerender(
    <Button disabled onClick={click}>
      Delete
    </Button>,
  );
  await user.click(screen.getByRole("button"));
  expect(click).toHaveBeenCalledOnce();
});
it("explicit submit buttons and secondary styling are forwarded", async () => {
  const submit = vi.fn((event) => event.preventDefault());
  render(
    <form onSubmit={submit}>
      <Button type="submit" variant="secondary">
        Save
      </Button>
    </form>,
  );
  await userEvent.setup().click(screen.getByRole("button", { name: "Save" }));
  expect(submit).toHaveBeenCalledOnce();
  expect(screen.getByRole("button")).toHaveClass("secondary");
});
it("Field associates its label with Input and includes optional help", async () => {
  const change = vi.fn();
  render(
    <Field label="Server" htmlFor="server" hint="Hostname only">
      <Input id="server" className="server" defaultValue="old" onChange={change} required />
    </Field>,
  );
  const input = screen.getByRole("textbox", { name: "Server" });
  expect(input).toHaveClass("input", "server");
  expect(input).toBeRequired();
  expect(screen.getByText("Hostname only")).toBeVisible();
  await userEvent.setup().type(input, "x");
  expect(input).toHaveValue("oldx");
  expect(change).toHaveBeenCalledOnce();
});
it("Select forwards labels, options, selection changes and disabled state", async () => {
  const change = vi.fn();
  const { rerender } = render(
    <Select aria-label="Layout" defaultValue="poster" onChange={change} className="layout">
      <option value="poster">Poster</option>
      <option value="banner">Banner</option>
    </Select>,
  );
  const select = screen.getByRole("combobox", { name: "Layout" });
  await userEvent.setup().selectOptions(select, "banner");
  expect(select).toHaveValue("banner");
  expect(select).toHaveClass("input", "layout");
  expect(change).toHaveBeenCalledOnce();
  rerender(
    <Select aria-label="Layout" disabled>
      <option>Banner</option>
    </Select>,
  );
  expect(screen.getByRole("combobox")).toBeDisabled();
});
it("Textarea preserves multiline input, sizing, and blur callbacks", async () => {
  const blur = vi.fn();
  render(
    <Field label="Notes" htmlFor="notes">
      <Textarea id="notes" rows={4} defaultValue={"first\nsecond"} onBlur={blur} />
    </Field>,
  );
  const input = screen.getByRole("textbox", { name: "Notes" });
  expect(input).toHaveValue("first\nsecond");
  expect(input).toHaveAttribute("rows", "4");
  await userEvent.setup().click(input);
  await userEvent.setup().tab();
  expect(blur).toHaveBeenCalledOnce();
});
it("route failures expose the error and allow a retry", async () => {
  const reset = vi.fn();
  render(<RouteError error={new Error("Server unavailable")} reset={reset} />);
  expect(screen.getByRole("alert")).toHaveTextContent("Server unavailable");
  await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
  expect(reset).toHaveBeenCalledOnce();
});
it.each([
  [-1, "0"],
  [0.6, "0.6"],
  [2, "1"],
])("fanart bounds opacity %s and uses authenticated cached artwork", (opacity, expected) => {
  const { container } = render(<FanartBackground slug="tvmaze83" opacity={opacity} />);
  expect(container.firstChild).toHaveStyle({ opacity: expected });
  expect(container.querySelector("img")).toHaveAttribute(
    "src",
    "/cache/images/tvmaze/83.fanart.jpg",
  );
  expect(container.firstChild).toHaveAttribute("aria-hidden", "true");
});
it("fanart suppresses missing artwork and malformed show identifiers", () => {
  const { container, rerender } = render(<FanartBackground slug="invalid" opacity={0.3} />);
  expect(container).toBeEmptyDOMElement();
  rerender(<FanartBackground slug="tvdb83" opacity={0.3} />);
  fireEvent.error(container.querySelector("img")!);
  expect(container).toBeEmptyDOMElement();
});
