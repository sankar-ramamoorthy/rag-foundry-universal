import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";
import {
  GEN_A,
  REPO_A,
  askProfiled,
  askWithEffective,
  fail,
  makeApi,
  ok,
  productModels,
  type FakeApi,
} from "./test/fakeApi";

async function openRepo(api: FakeApi) {
  const user = userEvent.setup();
  render(<App api={api} />);
  await user.selectOptions(await screen.findByLabelText(/repository/i), REPO_A);
  await screen.findByLabelText(/question/i);
  return user;
}

async function openModelControls(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByText("Model and settings"));
}

async function ask(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText(/question/i), "What does it do?");
  await user.click(screen.getByRole("button", { name: "Ask" }));
}

describe("Ask model and settings controls", () => {
  it("sends the plain request when nothing was changed", async () => {
    const api = makeApi();
    const user = await openRepo(api);
    await ask(user);
    await screen.findByRole("article");
    expect(api.ask).toHaveBeenCalledWith(REPO_A, GEN_A, "What does it do?");
  });

  it("offers presets and discovered models and sends the chosen one", async () => {
    const api = makeApi();
    const user = await openRepo(api);
    await openModelControls(user);
    const select = await screen.findByLabelText("Model");
    expect(within(select).getByRole("option", { name: /server default/i })).toBeTruthy();
    expect(within(select).getByRole("option", { name: /smart/ })).toBeTruthy();
    await waitFor(() => expect(api.modelCatalog).toHaveBeenCalledWith("local"));
    await user.selectOptions(select, "local/llama3:8b");
    await ask(user);
    await screen.findByRole("article");
    expect(api.ask).toHaveBeenCalledWith(
      REPO_A,
      GEN_A,
      "What does it do?",
      expect.objectContaining({ model: "local/llama3:8b" }),
    );
  });

  it("accepts a custom identifier without any listing or registration", async () => {
    const api = makeApi();
    const user = await openRepo(api);
    await openModelControls(user);
    await user.selectOptions(await screen.findByLabelText("Model"), "__custom__");
    await user.type(screen.getByLabelText("Custom model identifier"), "near/never-listed");
    await user.click(screen.getByRole("button", { name: "Check route" }));
    expect(await screen.findByText(/Routes to openai.never-listed/)).toBeInTheDocument();
    await ask(user);
    await screen.findByRole("article");
    expect(api.ask).toHaveBeenCalledWith(
      REPO_A,
      GEN_A,
      "What does it do?",
      expect.objectContaining({ model: "near/never-listed" }),
    );
  });

  it("still asks with a custom identifier when discovery and resolution fail", async () => {
    const api = makeApi({
      models: async () => fail("unavailable", "no model service"),
    });
    const user = await openRepo(api);
    await openModelControls(user);
    expect(await screen.findByText(/model list is not available/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Custom model identifier"), "ollama/anything:1b");
    await ask(user);
    await screen.findByRole("article");
    expect(api.ask).toHaveBeenCalledWith(
      REPO_A,
      GEN_A,
      "What does it do?",
      expect.objectContaining({ model: "ollama/anything:1b" }),
    );
  });

  it("keeps advanced settings collapsed and shows only what the kind supports", async () => {
    const api = makeApi();
    const user = await openRepo(api);
    await openModelControls(user);
    const advanced = screen.getByText("Advanced settings").closest("details")!;
    expect(advanced.open).toBe(false);
    await user.click(screen.getByText("Advanced settings"));
    expect(screen.getByLabelText("Temperature")).toBeInTheDocument();
    // Reasoning offers the Ollama-only on/off for the default (Ollama) preset.
    const reasoning = screen.getByLabelText("Reasoning");
    expect(within(reasoning).getByRole("option", { name: "off" })).toBeTruthy();
    await user.selectOptions(await screen.findByLabelText("Model"), "smart");
    expect(
      within(screen.getByLabelText("Reasoning")).queryByRole("option", { name: "off" }),
    ).toBeNull();
  });

  it("explains that the context window is set by evidence capacity", async () => {
    const api = makeApi();
    const user = await openRepo(api);
    await openModelControls(user);
    await user.click(screen.getByText("Advanced settings"));
    expect(screen.queryByLabelText(/context window/i)).toBeNull();
    expect(screen.getByText(/context window is set by evidence capacity/i)).toBeInTheDocument();
    // An intended reserve is not an enforced cap.
    expect(screen.queryByText(/answer length is capped/i)).toBeNull();
    expect(screen.getByText(/no output limit is sent/i)).toBeInTheDocument();
    const maxTokens = screen.getByLabelText("Max output tokens") as HTMLInputElement;
    expect(maxTokens.max).toBe(String(productModels.ask_capacity.max_tokens_limit));
  });

  it("sends only the settings the user changed, with numbers as numbers", async () => {
    const api = makeApi();
    const user = await openRepo(api);
    await openModelControls(user);
    await user.click(screen.getByText("Advanced settings"));
    await user.type(screen.getByLabelText("Temperature"), "0.3");
    await user.type(screen.getByLabelText("Seed"), "7");
    await user.selectOptions(screen.getByLabelText("Reasoning"), "off");
    await ask(user);
    await screen.findByRole("article");
    expect(api.ask).toHaveBeenCalledWith(
      REPO_A,
      GEN_A,
      "What does it do?",
      { settings: { temperature: 0.3, seed: 7, reasoning: "off" } },
    );
  });

  it("warns when the chosen model is hosted", async () => {
    const api = makeApi();
    const user = await openRepo(api);
    await openModelControls(user);
    expect(screen.queryByText(/sent to a hosted provider/i)).toBeNull();
    await user.selectOptions(await screen.findByLabelText("Model"), "smart");
    expect(screen.getByText(/sent to a hosted provider/i)).toBeInTheDocument();
  });

  it("requests a capture only when asked to, and shows the record", async () => {
    const api = makeApi({ ask: vi.fn(async () => ok(askWithEffective)) });
    const user = await openRepo(api);
    await openModelControls(user);
    await user.click(screen.getByLabelText(/capture this request/i));
    await ask(user);
    await screen.findByRole("article");
    expect(api.ask).toHaveBeenCalledWith(
      REPO_A,
      GEN_A,
      "What does it do?",
      { capture: true },
    );
    expect(screen.getByText("0123456789abcdef0123456789abcdef")).toBeInTheDocument();
  });

  it("hides capture when the deployment does not offer it", async () => {
    const api = makeApi({
      models: async () =>
        ok({ ...productModels, capture: { per_request: false } }),
    });
    const user = await openRepo(api);
    await openModelControls(user);
    await screen.findByLabelText("Model");
    expect(screen.queryByLabelText(/capture this request/i)).toBeNull();
  });

  it("separates configured, measured and enforced values when nothing was verified", async () => {
    const api = makeApi({ ask: async () => ok(askWithEffective) });
    const user = await openRepo(api);
    await ask(user);
    const article = await screen.findByRole("article");
    await user.click(within(article).getByText("Execution details"));
    expect(article).toHaveTextContent("ollama/qwen3:4b");
    expect(article).toHaveTextContent(/not hosted/i);
    expect(article).toHaveTextContent("temperature");
    // measured
    expect(article).toHaveTextContent(/7 passages delivered/i);
    expect(article).toHaveTextContent(/3900 of a 4096-byte/i);
    // not verified, not enforced: never a number or a zero in their place
    expect(article).toHaveTextContent(/window was not verified/i);
    expect(article).toHaveTextContent(/no output limit was sent/i);
    expect(article).toHaveTextContent(/2048 tokens.*configured.*not enforced/i);
    expect(article).not.toHaveTextContent(/unknown tokens/i);
    expect(article).not.toHaveTextContent(/0 passages/i);
  });

  it("reports a verified window and an enforced output limit as enforced", async () => {
    const api = makeApi({ ask: async () => ok(askProfiled) });
    const user = await openRepo(api);
    await ask(user);
    const article = await screen.findByRole("article");
    await user.click(within(article).getByText("Execution details"));
    expect(article).toHaveTextContent(/window 8192 tokens.*verified.*profile.*sent to the provider/i);
    expect(article).toHaveTextContent(/output limit 2048 tokens.*sent to the provider/i);
    expect(article).toHaveTextContent(/5 passages delivered/i);
  });

  it("calls a preset a preset and shows an endpoint only when there is one", async () => {
    const preset = makeApi({ ask: async () => ok(askWithEffective) });
    let user = await openRepo(preset);
    await ask(user);
    let article = await screen.findByRole("article");
    await user.click(within(article).getByText("Execution details"));
    expect(article).toHaveTextContent(/preset default/i);
    expect(article).not.toHaveTextContent(/endpoint default/i);
    expect(article).not.toHaveTextContent(/endpoint /i);
  });

  it("names the endpoint when the request addressed one", async () => {
    const effective = {
      ...askWithEffective.effective!,
      alias: null,
      endpoint: "near",
    };
    const api = makeApi({
      ask: async () => ok({ ...askWithEffective, effective }),
    });
    const user = await openRepo(api);
    await ask(user);
    const article = await screen.findByRole("article");
    await user.click(within(article).getByText("Execution details"));
    expect(article).toHaveTextContent(/endpoint near/i);
    expect(article).not.toHaveTextContent(/preset/i);
  });

  it("states a fallback plainly", async () => {
    const effective = {
      ...askWithEffective.effective!,
      fallback_used: true,
      attempted_models: ["ollama/a", "ollama/b"],
      capacity: {
        ...askWithEffective.effective!.capacity!,
        skipped_candidates: [{ model: "ollama/a", reason: "too small" }],
      },
    };
    const api = makeApi({
      ask: async () => ok({ ...askWithEffective, effective }),
    });
    const user = await openRepo(api);
    await ask(user);
    const article = await screen.findByRole("article");
    await user.click(within(article).getByText("Execution details"));
    expect(article).toHaveTextContent(/fell back/i);
    expect(article).toHaveTextContent("ollama/a: too small");
  });

  it("shows a rejected setting as a recoverable error naming the field", async () => {
    const api = makeApi({
      ask: async () =>
        fail("invalid_request", "num_ctx: not supported here", 422),
    });
    const user = await openRepo(api);
    await ask(user);
    expect(await screen.findByRole("alert")).toHaveTextContent(/num_ctx/);
  });
});
