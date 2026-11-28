import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { ConfigurationForm } from "./ConfigurationForm";
import { MetadataSettings } from "./MetadataSettings";
import type { FieldSpec } from "./configuration";

afterEach(cleanup);
vi.mock("../../lib/api", () => ({ api: vi.fn() }));
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api).mockResolvedValue({});
});
const specs: FieldSpec[] = [
  {
    path: "webInterface.port",
    section: "general",
    type: "integer",
    label: "Web port",
    hint: "",
    group: "Web server",
  },
  {
    path: "webInterface.password",
    section: "general",
    type: "string",
    label: "Password",
    hint: "",
    group: "Web server",
  },
  {
    path: "anime.enabled",
    section: "general",
    type: "boolean",
    label: "Enable anime",
    hint: "",
    group: "Anime",
  },
];
const data = {
  webInterface: { port: 8081, password: "unchanged-secret" },
  anime: { enabled: false },
};
function client() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
}

it("saves only changed typed fields and preserves untouched passwords", async () => {
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={client()}>
      <ConfigurationForm specs={specs} data={data} />
    </QueryClientProvider>,
  );
  await user.clear(screen.getByLabelText("Web port"));
  await user.type(screen.getByLabelText("Web port"), "8090");
  await user.click(screen.getByLabelText("Enable anime"));
  await user.click(screen.getAllByRole("button", { name: "Save Changes" })[0]!);
  await waitFor(() => expect(api).toHaveBeenCalledOnce());
  const options = vi.mocked(api).mock.calls[0]?.[1];
  expect(JSON.parse(String(options?.body))).toEqual({
    webInterface: { port: 8090 },
    anime: { enabled: true },
  });
  expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
  expect(await screen.findByText("Settings saved.")).toBeInTheDocument();
});

it("does not silently convert an empty number into zero", async () => {
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={client()}>
      <ConfigurationForm specs={specs} data={data} />
    </QueryClientProvider>,
  );
  await user.clear(screen.getByLabelText("Web port"));
  const form = screen.getAllByRole("button", { name: "Save Changes" })[0]!.closest("form");
  if (!form) throw new Error("Missing settings form");
  fireEvent.submit(form);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Web port must be a valid whole number.",
  );
  expect(api).not.toHaveBeenCalled();
});

it("preserves metadata provider identity and unchanged artwork options", async () => {
  const user = userEvent.setup();
  const metadata = {
    metadataProviders: { kodi: { id: "kodi", name: "Kodi", poster: false, fanart: true } },
  };
  render(
    <QueryClientProvider client={client()}>
      <MetadataSettings metadata={metadata} />
    </QueryClientProvider>,
  );
  await user.click(screen.getByLabelText("poster"));
  await user.click(screen.getAllByRole("button", { name: "Save Changes" })[0]!);
  await waitFor(() => expect(api).toHaveBeenCalledOnce());
  const options = vi.mocked(api).mock.calls[0]?.[1];
  expect(JSON.parse(String(options?.body))).toEqual({
    metadata: {
      metadataProviders: { kodi: { id: "kodi", name: "Kodi", poster: true, fanart: true } },
    },
  });
});

it("keeps drafts after failed saves and disables every save button while pending", async () => {
  let reject!: (error: Error) => void;
  vi.mocked(api)
    .mockReturnValueOnce(
      new Promise((_resolve, fail) => {
        reject = fail;
      }),
    )
    .mockResolvedValue({});
  render(
    <QueryClientProvider client={client()}>
      <ConfigurationForm specs={specs} data={data} />
    </QueryClientProvider>,
  );
  fireEvent.change(screen.getByLabelText("Web port"), { target: { value: "8099" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Save Changes" })[0]!);
  const pending = await screen.findAllByRole("button", { name: "Saving…" });
  pending.forEach((button) => expect(button).toBeDisabled());
  reject(new Error("Save failed"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Save failed");
  expect(screen.getByLabelText("Web port")).toHaveValue(8099);
  fireEvent.click(screen.getAllByRole("button", { name: "Save Changes" })[0]!);
  expect(await screen.findByText("Settings saved.")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(api).toHaveBeenCalledTimes(2);
});

it("submitting an unchanged form does not write configuration", async () => {
  render(
    <QueryClientProvider client={client()}>
      <ConfigurationForm specs={specs} data={data} />
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getAllByRole("button", { name: "Save Changes" })[0]!);
  expect(api).not.toHaveBeenCalled();
  expect(screen.queryByText("Settings saved.")).not.toBeInTheDocument();
});

it.each(["GitHub", "AniDB", "pyTivo"])(
  "preserves the authored %s group name without splitting brand capitalization",
  (group) => {
    render(
      <QueryClientProvider client={client()}>
        <ConfigurationForm specs={[{ ...specs[0]!, group }]} data={data} />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("heading", { name: group })).toBeVisible();
    expect(screen.getByRole("group", { name: group })).toBeInTheDocument();
  },
);

it("disables unsupported metadata capabilities and preserves their saved values", async () => {
  render(
    <QueryClientProvider client={client()}>
      <MetadataSettings
        metadata={{
          metadataProviders: {
            tivo: {
              id: "tivo",
              name: "TiVo",
              poster: false,
              showMetadata: false,
              example: { poster: "not supported", showMetadata: "series.txt" },
            },
          },
        }}
      />
    </QueryClientProvider>,
  );
  expect(screen.getByLabelText("poster")).toBeDisabled();
  expect(screen.getByLabelText("poster")).toHaveAccessibleDescription("not supported");
  expect(screen.getByText("series.txt")).toBeInTheDocument();
  fireEvent.click(screen.getByLabelText("show Metadata"));
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await waitFor(() => expect(api).toHaveBeenCalledOnce());
  expect(JSON.parse(String(vi.mocked(api).mock.calls[0]?.[1]?.body))).toEqual({
    metadata: {
      metadataProviders: { tivo: { id: "tivo", name: "TiVo", poster: false, showMetadata: true } },
    },
  });
});
