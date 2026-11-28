import { createElement, type ReactNode } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DevelopmentTools } from "./DevelopmentTools";
import { router } from "../router";
const dependencies = vi.hoisted(() => ({ devtools: vi.fn(), routerPanel: vi.fn(), form: vi.fn() }));
vi.mock("../router", () => ({ router: { fixture: "application-router" } }));
vi.mock("@tanstack/react-devtools", () => ({
  TanStackDevtools: (props: {
    eventBusConfig: object;
    plugins: { name: string; render: ReactNode }[];
  }) => {
    dependencies.devtools(props);
    return createElement(
      "div",
      {},
      props.plugins.map((plugin) =>
        createElement("section", { key: plugin.name, "aria-label": plugin.name }, plugin.render),
      ),
    );
  },
}));
vi.mock("@tanstack/react-query-devtools", () => ({
  ReactQueryDevtoolsPanel: () => createElement("span", {}, "Query inspector"),
}));
vi.mock("@tanstack/react-router-devtools", () => ({
  TanStackRouterDevtoolsPanel: (props: object) => {
    dependencies.routerPanel(props);
    return createElement("span", {}, "Router inspector");
  },
}));
vi.mock("@tanstack/react-form-devtools", () => ({
  formDevtoolsPlugin: () => {
    dependencies.form();
    return { name: "TanStack Form", render: createElement("span", {}, "Form inspector") };
  },
}));
afterEach(cleanup);
it("registers Query, Router and Form panels inside the CSS isolation boundary without a server bus", () => {
  const { container } = render(<DevelopmentTools />);
  expect(container.firstChild).toHaveClass("medusa-devtools");
  expect(screen.getByRole("region", { name: "TanStack Query" })).toHaveTextContent(
    "Query inspector",
  );
  expect(screen.getByRole("region", { name: "TanStack Router" })).toHaveTextContent(
    "Router inspector",
  );
  expect(screen.getByRole("region", { name: "TanStack Form" })).toHaveTextContent("Form inspector");
  expect(dependencies.devtools.mock.calls[0]?.[0].eventBusConfig).toEqual({
    connectToServerBus: false,
  });
  expect(dependencies.routerPanel).toHaveBeenCalledWith({ router });
  expect(dependencies.form).toHaveBeenCalledOnce();
});
