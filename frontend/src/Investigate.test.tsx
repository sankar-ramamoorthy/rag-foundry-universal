import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type { Schemas } from "./api/client";
import { InvestigatePanel, MAX_WAIT_MS, stopReasonLabel } from "./components/InvestigatePanel";
import {
  GEN_A,
  GEN_B,
  REPO_A,
  citationText,
  fail,
  makeApi,
  ok,
  partialRecord,
  runningRecord,
  type FakeApi,
} from "./test/fakeApi";

type Rec = Schemas["ProductInvestigation"];
const finished = (over: Partial<Rec> = {}): Rec => ({ ...partialRecord, ...over });

function enabledApi(overrides: Parameters<typeof makeApi>[0] = {}) {
  return makeApi({
    capabilities: vi.fn(async () => ok({ ask: true, investigate: true })),
    ...overrides,
  });
}

async function openAndInvestigate(api: FakeApi, question = "Where is recovery?") {
  const user = userEvent.setup();
  render(<App api={api} investigatePollMs={5} />);
  await user.selectOptions(await screen.findByLabelText(/repository/i), REPO_A);
  const panel = await screen.findByRole("region", { name: "Investigate" });
  const textarea = panel.querySelector("textarea") as HTMLTextAreaElement;
  await user.type(textarea, question);
  await user.click(panel.querySelector("button[type=submit]") as HTMLButtonElement);
  return user;
}

describe("capability gating", () => {
  it("hides Investigate unless the deployment enables it, and Ask is unaffected", async () => {
    const api = makeApi();
    const user = userEvent.setup();
    render(<App api={api} />);
    await user.selectOptions(await screen.findByLabelText(/repository/i), REPO_A);
    await screen.findByRole("region", { name: "Ask" });
    expect(screen.queryByRole("region", { name: "Investigate" })).toBeNull();
  });

  it("hides Investigate when the capability lookup fails", async () => {
    const api = makeApi({
      capabilities: vi.fn(async () => fail("network", "unreachable", 0)),
    });
    const user = userEvent.setup();
    render(<App api={api} />);
    await user.selectOptions(await screen.findByLabelText(/repository/i), REPO_A);
    await screen.findByRole("region", { name: "Ask" });
    expect(screen.queryByRole("region", { name: "Investigate" })).toBeNull();
  });
});

describe("Investigate run record", () => {
  it("starts a generation-pinned run and polls until it finishes", async () => {
    const api = enabledApi();
    api.getInvestigation
      .mockResolvedValueOnce(ok(runningRecord))
      .mockResolvedValue(ok(finished()));
    await openAndInvestigate(api);
    expect(api.startInvestigation).toHaveBeenCalledWith(REPO_A, GEN_A, "Where is recovery?");
    expect(await screen.findByText(/Account recovery is handled in auth.py/)).toBeInTheDocument();
    expect(api.getInvestigation).toHaveBeenCalledWith(REPO_A, runningRecord.run_id);
    expect(api.getInvestigation.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("shows findings, admitted evidence, open gaps and the stop reason for a partial run", async () => {
    await openAndInvestigate(enabledApi());
    expect(await screen.findByText(/Partial: some statements/)).toBeInTheDocument();
    expect(screen.getByText(/repeated an action and was stopped/i)).toBeInTheDocument();
    expect(screen.getByText("app/auth.py")).toBeInTheDocument();
    expect(screen.getByText("The email template was not read.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Open gaps" })).toBeInTheDocument();
  });

  it("treats no findings as a normal result with its reason", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(
      ok(finished({ outcome: "none", stop_reason: "invalid_model_output", findings: [], open_gaps: [] })),
    );
    await openAndInvestigate(api);
    expect(await screen.findByText("No supported findings")).toBeInTheDocument();
    expect(screen.getByText(/could not accept/i)).toBeInTheDocument();
    expect(screen.getByText("No findings were recorded.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says Foundry could not read the evidence when the first read failed, not that a service was unreachable", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(
      ok(finished({ outcome: "none", stop_reason: "foundry_unavailable", findings: [], open_gaps: [] })),
    );
    await openAndInvestigate(api);
    expect(await screen.findByText("No supported findings")).toBeInTheDocument();
    expect(screen.getByText(/Foundry could not read the repository's evidence\./)).toBeInTheDocument();
    expect(screen.getByText("No findings were recorded.")).toBeInTheDocument();
    expect(screen.queryByText(/could not reach/i)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows an unknown stop reason and outcome through the default branch", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(
      ok(finished({ outcome: "unknown", stop_reason: "a_reason_added_later", findings: [] })),
    );
    await openAndInvestigate(api);
    expect(await screen.findByText("Result not classified")).toBeInTheDocument();
    expect(screen.getByText(/Stopped: a_reason_added_later/)).toBeInTheDocument();
  });

  it("labels fixture runs as synthetic", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(ok(finished({ evidence_mode: "fixture" })));
    await openAndInvestigate(api);
    expect(await screen.findByText(/synthetic fixture data/i)).toBeInTheDocument();
  });

  it("opens an admitted reference in the shared viewer, pinned to its generation", async () => {
    const api = enabledApi();
    const user = await openAndInvestigate(api);
    await user.click(await screen.findByRole("button", { name: "Show lines 10–14" }));
    expect(api.source).toHaveBeenCalledWith(REPO_A, GEN_A, "app/auth.py", 1, 24);
    await screen.findByRole("region", { name: "Source viewer" });
    await waitFor(() =>
      expect(
        Array.from(document.querySelectorAll("tr[data-highlighted=true]")).map(
          (r) => (r as HTMLElement).dataset.line,
        ),
      ).toEqual(["10", "11", "12", "13", "14"]),
    );
  });

  it("disables the jump for evidence from an older generation", async () => {
    const api = enabledApi();
    const old = finished();
    old.findings = [
      {
        statement: "Old claim",
        evidence: [{ ...partialRecord.findings![0]!.evidence[0]!, generation_id: GEN_B }],
      },
    ];
    api.getInvestigation.mockResolvedValue(ok(old));
    await openAndInvestigate(api);
    expect(await screen.findByText(/older generation: the source jump is disabled/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /show lines/i })).toBeNull();
    expect(api.source).not.toHaveBeenCalled();
  });
});

describe("Investigate failure handling", () => {
  it("shows the service as unavailable and leaves Ask usable", async () => {
    const api = enabledApi({
      startInvestigation: vi.fn(async () =>
        fail("unavailable", "The investigation service is unavailable"),
      ),
    });
    const user = await openAndInvestigate(api);
    expect(await screen.findByRole("alert")).toHaveTextContent(/investigation service is unavailable/i);
    expect(screen.getByText(/ask is still available/i)).toBeInTheDocument();
    // Ask still works.
    const ask = screen.getByRole("region", { name: "Ask" });
    await user.type(ask.querySelector("textarea") as HTMLTextAreaElement, "still works?");
    await user.click(ask.querySelector("button[type=submit]") as HTMLButtonElement);
    expect(await screen.findByText("It does X.")).toBeInTheDocument();
  });

  it("rejects a run that ends because the generation changed and offers a refresh", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(fail("stale", "generation changed", 409));
    await openAndInvestigate(api);
    expect(await screen.findByText(/this repository was re-indexed/i)).toBeInTheDocument();
    expect(screen.queryByText(/Account recovery/)).toBeNull();
  });

  it("refuses to start against a stale generation", async () => {
    const api = enabledApi({
      startInvestigation: vi.fn(async () => fail("stale", "not current", 409)),
    });
    await openAndInvestigate(api);
    expect(await screen.findByText(/this repository was re-indexed/i)).toBeInTheDocument();
  });

  it("reports a polling failure on that run without crashing", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(fail("unavailable", "service went away"));
    await openAndInvestigate(api);
    expect(await screen.findByRole("alert")).toHaveTextContent(/service went away/);
  });

  it("stops polling when the panel goes away", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(ok(runningRecord));
    const user = userEvent.setup();
    const { unmount } = render(<App api={api} investigatePollMs={5} />);
    await user.selectOptions(await screen.findByLabelText(/repository/i), REPO_A);
    const panel = await screen.findByRole("region", { name: "Investigate" });
    await user.type(panel.querySelector("textarea") as HTMLTextAreaElement, "q");
    await user.click(panel.querySelector("button[type=submit]") as HTMLButtonElement);
    await waitFor(() => expect(api.getInvestigation).toHaveBeenCalled());
    unmount();
    const calls = api.getInvestigation.mock.calls.length;
    await new Promise((r) => setTimeout(r, 40));
    expect(api.getInvestigation.mock.calls.length).toBeLessThanOrEqual(calls + 1);
  });
});

describe("stopReasonLabel", () => {
  it("covers documented reasons and falls back for new ones", () => {
    expect(stopReasonLabel("repeated_action")).toMatch(/repeated an action/);
    expect(stopReasonLabel("brand_new")).toBe("Stopped: brand_new");
    expect(stopReasonLabel(null)).toBe("");
  });
});


describe("supported outcome, recorded excerpts and stop reasons", () => {
  it("words a supported run without overclaiming", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(
      ok(finished({ outcome: "complete", completion_detail: "supported", stop_reason: "finished" })),
    );
    await openAndInvestigate(api);
    expect(await screen.findByText(/Supported: each finding has verified citations/)).toBeInTheDocument();
    expect(screen.getByText(/confirm the lines exist, not that they prove the statement/)).toBeInTheDocument();
    expect(screen.getByText(/The investigation finished\./)).toBeInTheDocument();
  });

  it("labels the documented stop reasons and leaves new ones to the default", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(ok(finished({ stop_reason: "time_budget" })));
    await openAndInvestigate(api);
    expect(await screen.findByText(/It ran out of time\./)).toBeInTheDocument();
    for (const reason of [
      "token_budget",
      "cost_budget",
      "cost_cap",
      "cost_unknown",
      "model_exhausted",
      "scope_mismatch",
      "invalid_source",
    ]) {
      expect(stopReasonLabel(reason)).not.toBe(`Stopped: ${reason}`);
    }
  });

  it("shows the recorded excerpt, labeled as recorded and not the current source", async () => {
    const api = enabledApi();
    const user = await openAndInvestigate(api);
    await user.click(await screen.findByRole("button", { name: "Show recorded excerpt" }));
    const figure = await screen.findByRole("figure", { name: "Recorded excerpt" });
    expect(api.getInvestigationCitation).toHaveBeenCalledWith(REPO_A, partialRecord.run_id, "c1");
    expect(figure).toHaveTextContent(/stored; it is not read from the repository now/i);
    expect(figure).toHaveTextContent(citationText.generation_id);
    expect(figure).toHaveTextContent("def recover(account):");
  });

  it("renders a recorded excerpt as text, never as markup", async () => {
    const api = enabledApi({
      getInvestigationCitation: vi.fn(async () =>
        ok({
          ...citationText,
          text: ["<img src=x onerror=alert(1)>", "<b>bold</b>", ""].join(String.fromCharCode(10)),
        }),
      ),
    });
    const user = await openAndInvestigate(api);
    await user.click(await screen.findByRole("button", { name: "Show recorded excerpt" }));
    await screen.findByRole("figure", { name: "Recorded excerpt" });
    expect(document.querySelector("figure img")).toBeNull();
    expect(document.querySelector("figure b")).toBeNull();
    expect(screen.getByRole("figure", { name: "Recorded excerpt" })).toHaveTextContent("<img src=x onerror=alert(1)>");
  });

  it("keeps the recorded excerpt available for evidence from an older generation", async () => {
    const api = enabledApi();
    const old = finished();
    old.findings = [
      {
        statement: "Old claim",
        evidence: [
          { ...partialRecord.findings![0]!.evidence[0]!, generation_id: GEN_B, citation_id: "c1" },
        ],
      },
    ];
    api.getInvestigation.mockResolvedValue(ok(old));
    const user = await openAndInvestigate(api);
    expect(await screen.findByText(/older generation: the source jump is disabled/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /show lines/i })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Show recorded excerpt" }));
    expect(await screen.findByRole("figure", { name: "Recorded excerpt" })).toBeInTheDocument();
    expect(api.source).not.toHaveBeenCalled();
  });

  it("shows a missing excerpt as an error and offers no fake text", async () => {
    const api = enabledApi({
      getInvestigationCitation: vi.fn(async () => fail("not_found", "citation not found", 404)),
    });
    const user = await openAndInvestigate(api);
    await user.click(await screen.findByRole("button", { name: "Show recorded excerpt" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/citation not found/i);
    expect(screen.queryByRole("figure", { name: "Recorded excerpt" })).toBeNull();
  });

  it("offers no excerpt button for evidence without a citation id", async () => {
    const api = enabledApi();
    const rec = finished();
    rec.findings = [
      {
        statement: "No id",
        evidence: [{ ...partialRecord.findings![0]!.evidence[0]!, citation_id: null }],
      },
    ];
    api.getInvestigation.mockResolvedValue(ok(rec));
    await openAndInvestigate(api);
    await screen.findByText("No id");
    expect(screen.queryByRole("button", { name: "Show recorded excerpt" })).toBeNull();
  });
});

const ended = (status: "failed" | "cancelled", failure_code: string | null = null): Rec => ({
  ...runningRecord,
  status,
  failure_code,
});

describe("runs that end without an answer", () => {
  it.each([
    ["failed", "worker_timeout", /did not complete \(worker_timeout\)/],
    ["failed", "llm_unavailable", /model gateway was unavailable/],
    ["cancelled", null, /was cancelled/],
  ] as const)("shows a %s run (%s) as its own result and stops polling", async (status, code, says) => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(ok(ended(status, code)));
    await openAndInvestigate(api);
    expect(await screen.findByText(says)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText("No findings were recorded.")).toBeNull();
    const calls = api.getInvestigation.mock.calls.length;
    await new Promise((r) => setTimeout(r, 30));
    expect(api.getInvestigation.mock.calls.length).toBe(calls);
  });
});

describe("limitations and rejected citations", () => {
  it("shows both, with each rejection's reason", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(
      ok(
        finished({
          limitations: ["Only one file was read."],
          rejected_citations: [{ statement: "Mail is sent here.", reason: "the lines were not read" }],
        }),
      ),
    );
    await openAndInvestigate(api);
    expect(await screen.findByRole("heading", { name: "Limitations" })).toBeInTheDocument();
    expect(screen.getByText("Only one file was read.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Rejected citations" })).toBeInTheDocument();
    expect(screen.getByText(/Mail is sent here\./)).toHaveTextContent("the lines were not read");
  });

  it("adds no empty sections when there are none", async () => {
    await openAndInvestigate(enabledApi());
    await screen.findByText(/Partial: some statements/);
    expect(screen.queryByRole("heading", { name: "Limitations" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Rejected citations" })).toBeNull();
  });
});

describe("long runs", () => {
  it("waits longer than the longest run plus its worker allowance", () => {
    expect(MAX_WAIT_MS).toBeGreaterThanOrEqual(330_000);
  });

  it("offers to check again instead of giving up, and shows a later result", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(ok(runningRecord));
    const user = userEvent.setup();
    render(
      <InvestigatePanel
        api={api}
        repoId={REPO_A}
        generationId={GEN_A}
        pollMs={5}
        maxWaitMs={10}
        onOpenSource={vi.fn()}
        onStale={vi.fn()}
      />,
    );
    await user.type(screen.getByRole("textbox"), "q");
    await user.click(screen.getByRole("button", { name: "Investigate" }));
    const again = await screen.findByRole("button", { name: "Check again" });
    api.getInvestigation.mockResolvedValue(ok(finished()));
    await user.click(again);
    expect(await screen.findByText(/Partial: some statements/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Check again" })).toBeNull();
  });
});

import menu from "../fixtures/product/investigation_options.json";

it("switches exact models and resets overrides without changing the previous run", async () => {
  const user = userEvent.setup();
  const api = enabledApi({
    investigationOptions: vi.fn(async () =>
      ok(menu.body as Schemas["InvestigationOptions"]),
    ),
    getInvestigation: vi.fn(async () =>
      ok(
        finished({
          execution: {
            gateway: {
              connection: "localdev",
              model: "ollama/alpha",
              kind: "ollama",
            },
            token_usage: {
              reported: { prompt_tokens: 0, completion_tokens: null },
            },
            cost: { charged: "0.020000", complete: false },
          },
        }),
      ),
    ),
  });
  render(
    <InvestigatePanel
      api={api}
      repoId={REPO_A}
      generationId={GEN_A}
      onOpenSource={() => {}}
      onStale={() => {}}
      pollMs={1}
    />,
  );
  await user.type(screen.getByLabelText("Question"), "What changed?");
  const submit = screen.getByRole("button", { name: "Investigate" });
  expect(submit).toBeDisabled();
  const connection = await screen.findByLabelText("Investigation connection");
  const model = screen.getByLabelText("Investigation model");
  await user.selectOptions(connection, "localdev");
  await user.selectOptions(model, "alpha");
  await user.selectOptions(screen.getByLabelText(/Action mode/), "native");
  await user.click(submit);
  await screen.findByText(/ollama\/alpha/);
  expect(screen.getByText(/input 0 · output Not reported/)).toBeInTheDocument();
  expect(screen.getByText(/0.020000/)).toBeInTheDocument();
  await user.selectOptions(model, "beta");
  await user.click(submit);
  await user.selectOptions(connection, "near");
  expect(submit).toBeDisabled();
  await user.selectOptions(model, "org/chat");
  await user.click(submit);
  expect(api.startInvestigation.mock.calls.map((call) => call[3])).toEqual([
    {
      connection: "localdev",
      model: "alpha",
      limits: { action_mode: "native" },
    },
    { connection: "localdev", model: "beta" },
    { connection: "near", model: "org/chat" },
  ]);
});

it("clears one-time credentials and keeps them out of the investigation payload", async () => {
  const user = userEvent.setup();
  const api = enabledApi({
    investigationOptions: vi.fn(async () =>
      ok(menu.body as Schemas["InvestigationOptions"]),
    ),
    configureInvestigation: vi.fn(async () => ok({ saved: true })),
  });
  render(
    <InvestigatePanel
      api={api}
      repoId={REPO_A}
      generationId={GEN_A}
      onOpenSource={() => {}}
      onStale={() => {}}
      pollMs={1}
    />,
  );
  await user.click(await screen.findByText("Operator setup"));
  await user.selectOptions(
    screen.getByLabelText("Operator action"),
    "initialize_near",
  );
  const key = screen.getByLabelText(/NEAR API key/);
  const secret = screen.getByLabelText("Gateway admin secret");
  await user.type(key, "synthetic-provider");
  await user.type(secret, "synthetic-admin");
  await user.click(screen.getByText("Apply operator change"));
  expect(api.configureInvestigation).toHaveBeenCalledWith(
    { action: "initialize_near" },
    "synthetic-admin",
    "synthetic-provider",
  );
  expect(key).toHaveValue("");
  expect(secret).toHaveValue("");
  expect(api.startInvestigation).not.toHaveBeenCalled();
});

describe("spec 024: documented findings are not presented as code-backed", () => {
  type Finding = NonNullable<Rec["findings"]>[number];
  const base = partialRecord.findings![0]!;
  const finding = (
    statement: string,
    evidence_basis: Finding["evidence_basis"],
    path: string,
    source_kind: "code" | "documentation",
  ): Finding => ({
    statement,
    evidence_basis,
    evidence: [{ ...base.evidence[0]!, path, source_kind }],
  });

  it("marks documentation-only findings and counts them in the summary", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(
      ok(
        finished({
          outcome: "complete",
          findings: [
            finding("The README says X.", "documentation_only", "README.md", "documentation"),
            finding("auth.py does Y.", "code", "app/auth.py", "code"),
          ],
        }),
      ),
    );
    await openAndInvestigate(api);
    expect(
      await screen.findByText(/Documented: supported only by documentation, not confirmed in code\./),
    ).toBeInTheDocument();
    expect(screen.getByText("Cites code.")).toBeInTheDocument();
    expect(
      screen.getByText(/1 of 2 findings rest on documentation only, not confirmed in code/),
    ).toBeInTheDocument();
    expect(screen.getByText("documentation", { selector: ".source-kind" })).toBeInTheDocument();
  });

  it("adds no documentation warning when findings cite code", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(
      ok(finished({ findings: [finding("auth.py does Y.", "code", "app/auth.py", "code")] })),
    );
    await openAndInvestigate(api);
    expect(await screen.findByText("Cites code.")).toBeInTheDocument();
    expect(screen.queryByText(/documentation only/)).toBeNull();
  });
});

describe("spec 025: configuration evidence is not presented as code-backed", () => {
  type Finding = NonNullable<Rec["findings"]>[number];
  const base = partialRecord.findings![0]!;
  const finding = (
    statement: string,
    evidence_basis: Finding["evidence_basis"],
    path: string,
    source_kind: "code" | "configuration" | "documentation",
  ): Finding => ({
    statement,
    evidence_basis,
    evidence: [{ ...base.evidence[0]!, path, source_kind }],
  });

  it("marks configuration-only findings and counts all without code", async () => {
    const api = enabledApi();
    api.getInvestigation.mockResolvedValue(
      ok(
        finished({
          outcome: "complete",
          findings: [
            finding("Compose declares X.", "configuration_only", "compose.yml", "configuration"),
            finding("The README says Y.", "documentation_only", "README.md", "documentation"),
            finding("auth.py does Z.", "code_and_configuration", "app/auth.py", "code"),
          ],
        }),
      ),
    );
    await openAndInvestigate(api);
    expect(
      await screen.findByText(/Configured: supported only by configuration, not confirmed in code\./),
    ).toBeInTheDocument();
    expect(screen.getByText("Cites code and configuration.")).toBeInTheDocument();
    expect(
      screen.getByText(/2 of 3 findings cite no code, not confirmed in code/),
    ).toBeInTheDocument();
    expect(screen.getByText("configuration", { selector: ".source-kind" })).toBeInTheDocument();
  });
});

describe("#557: run settings survive a page load", () => {
  function panel(api: FakeApi) {
    return render(
      <InvestigatePanel
        api={api}
        repoId={REPO_A}
        generationId={GEN_A}
        onOpenSource={() => {}}
        onStale={() => {}}
        pollMs={1}
      />,
    );
  }
  const withMenu = () =>
    enabledApi({
      investigationOptions: vi.fn(async () =>
        ok(menu.body as Schemas["InvestigationOptions"]),
      ),
    });

  it("restores the model and a changed value after the page is loaded again", async () => {
    const user = userEvent.setup();
    const first = panel(withMenu());
    await user.selectOptions(
      await screen.findByLabelText("Investigation connection"),
      "near",
    );
    await user.selectOptions(screen.getByLabelText("Investigation model"), "org/chat");
    await user.click(screen.getByText("Run settings and limits"));
    await user.type(screen.getByLabelText(/Output tokens per call/), "65536");
    first.unmount();

    panel(withMenu());
    expect(await screen.findByLabelText("Investigation connection")).toHaveValue("near");
    expect(screen.getByLabelText("Investigation model")).toHaveValue("org/chat");
    expect(screen.getByLabelText(/Output tokens per call/)).toHaveValue(65536);
  });

  it("drops a remembered model that is no longer offered", async () => {
    window.sessionStorage.setItem(
      "foundry.investigate.run-settings",
      JSON.stringify({
        connection: "near",
        model: "gone/model",
        fields: { max_tokens: "9" },
      }),
    );
    panel(withMenu());
    const connection = await screen.findByLabelText("Investigation connection");
    await waitFor(() => expect(connection).toHaveValue(""));
    expect(screen.getByLabelText("Investigation model")).toHaveValue("");
  });

  it("ignores damaged stored settings", async () => {
    window.sessionStorage.setItem("foundry.investigate.run-settings", "{not json");
    panel(withMenu());
    expect(await screen.findByLabelText("Investigation connection")).toHaveValue("");
  });
});

describe("#557: the context-limit stop names the setting", () => {
  it("names the setting and the value that applied", () => {
    const text = stopReasonLabel("context_exceeded", { planning_context_tokens: 16384 });
    expect(text).toMatch(/context limit was reached/);
    expect(text).toContain('"Planning context tokens"');
    expect(text).toContain("it was 16384");
  });

  it("says the default applied when the run did not record a value", () => {
    expect(stopReasonLabel("context_exceeded")).toMatch(/default applied/);
  });
});

describe("#551: repository eligibility", () => {
  function panel(body: Schemas["InvestigationOptions"]) {
    window.sessionStorage.clear();
    render(
      <InvestigatePanel
        api={enabledApi({ investigationOptions: vi.fn(async () => ok(body)) })}
        repoId={REPO_A}
        generationId={GEN_A}
        onOpenSource={() => {}}
        onStale={() => {}}
        pollMs={1}
      />,
    );
  }
  const body = menu.body as Schemas["InvestigationOptions"];

  it("treats every repository as eligible when there is no list", async () => {
    const user = userEvent.setup();
    panel({ ...body, permitted_repo_ids: null });
    await user.selectOptions(
      await screen.findByLabelText("Investigation connection"),
      "near",
    );
    await user.selectOptions(screen.getByLabelText("Investigation model"), "org/chat");
    await user.type(screen.getByLabelText("Question"), "What changed?");
    expect(screen.getByText(/Repository eligible/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Investigate" })).toBeEnabled();
  });

  it("says that the deployment restricts a repository outside the list", async () => {
    panel({ ...body, permitted_repo_ids: [] });
    expect(await screen.findByText(/restricts Investigate/)).toBeInTheDocument();
    expect(screen.getByLabelText("Investigation connection")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Investigate" })).toBeDisabled();
  });
});
