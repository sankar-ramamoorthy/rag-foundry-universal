import { useEffect, useState, type FormEvent } from "react";
import type { Schemas } from "../api/client";
import type { ProductApi } from "../api/productApi";

type Choice = Schemas["Selection"];
type Menu = Schemas["InvestigationOptions"];
type Change = Schemas["InvestigationSetup"];

/** Names of the run settings, shared with the messages that point at them. */
export const SETTING_LABELS: Record<string, string> = {
  action_mode: "Action mode",
  model_calls: "Model calls",
  tool_calls: "Tool calls",
  max_tokens: "Output tokens per call",
  max_total_tokens: "Token budget",
  temperature: "Temperature",
  top_p: "Top P",
  seed: "Seed",
  reasoning: "Reasoning",
  max_refusals: "Refusals",
  model_bytes: "Model bytes",
  wall_seconds: "Run time (seconds)",
  timeout_seconds: "Call timeout (seconds)",
  planning_context_tokens: "Planning context tokens",
  provider_context_tokens: "Provider context tokens",
  max_cost_usd: "Money budget (USD)",
};
const labels = SETTING_LABELS;

/** #557: the choice and its run settings last for the browser session, so a
 * reload does not send a changed value back to its default. Numbers and model
 * names only; nothing secret is kept, and nothing outlives the tab. */
const STORAGE_KEY = "foundry.investigate.run-settings";
type Saved = { connection: string; model: string; fields: Record<string, string> };

function loadSaved(): Saved {
  const empty: Saved = { connection: "", model: "", fields: {} };
  try {
    const value: unknown = JSON.parse(
      window.sessionStorage.getItem(STORAGE_KEY) ?? "null",
    );
    if (typeof value !== "object" || value === null) return empty;
    const { connection, model, fields } = value as Record<string, unknown>;
    if (typeof connection !== "string" || typeof model !== "string") return empty;
    const kept: Record<string, string> = {};
    if (typeof fields === "object" && fields !== null)
      for (const [k, v] of Object.entries(fields))
        if (typeof v === "string") kept[k] = v;
    return { connection, model, fields: kept };
  } catch {
    return empty;
  }
}

function save(value: Saved) {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(value));
  } catch {
    // Storage can be disabled or full. The settings then last for the page only.
  }
}

function Operator({
  api,
  refresh,
  models,
}: {
  api: ProductApi;
  refresh: () => void;
  models: string[];
}) {
  const [action, setAction] = useState<Change["action"]>("approve_near");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    const read = (name: string) => String(data.get(name) ?? "");
    const change: Change = { action };
    if (action === "declare_price") {
      change.price = {
        model: read("model"),
        input_per_million: read("input"),
        output_per_million: read("output"),
        valid_until: new Date(read("expiry") + "Z")
          .toISOString()
          .replace(".000Z", "Z"),
      };
    }
    const secret = read("secret");
    event.currentTarget.querySelector<HTMLInputElement>(
      'input[name="secret"]',
    )!.value = "";
    const key = event.currentTarget.querySelector<HTMLInputElement>(
      'input[name="nearKey"]',
    );
    if (key) key.value = "";
    setBusy(true);
    const result = await api.configureInvestigation(
      change,
      secret,
      key ? read("nearKey") : undefined,
    );
    setBusy(false);
    setMessage(
      result.ok
        ? key
          ? "Key saved. Approve the NEAR AI endpoint separately."
          : "Gateway updated."
        : result.error.message,
    );
    if (result.ok) refresh();
  }
  if (window.isSecureContext === false) {
    return <p>Open Foundry over HTTPS or localhost to configure credentials.</p>;
  }
  return (
    <details className="advanced">
      <summary>Operator setup</summary>
      <p className="hint">
        Use a trusted local page. Approving a configured endpoint allows all its
        models. Hosted requests can send repository evidence to NEAR AI.
      </p>
      <form method="post" onSubmit={save} autoComplete="off">
        <fieldset disabled={busy} className="invest-grid">
          <label>
            Operator action
            <select
              value={action}
              onChange={(e) => {
                setAction(e.target.value as Change["action"]);
                setMessage("");
              }}
            >
              <option value="initialize_near">
                Set up NEAR AI for the first time
              </option>
              <option value="approve_near">
                Approve configured NEAR AI endpoint
              </option>
              <option value="enable_local">Enable standard local Ollama</option>
              <option value="declare_price">Declare NEAR AI prices</option>
            </select>
          </label>
          {action === "initialize_near" && (
            <label>
              NEAR API key
              <input
                type="password"
                autoComplete="off"
                required
                name="nearKey"
              />
              <small>
                Checked with cloud-platform.near.ai without running a model.
                Saved once in private gateway storage for cloud-api.near.ai.
                Existing keys cannot be replaced here.
              </small>
            </label>
          )}
          {action === "declare_price" && (
            <>
              <label>
                Priced NEAR model
                <select required name="model" defaultValue="">
                  <option value="">Choose model</option>
                  {models.map((m) => (
                    <option key={m}>{m}</option>
                  ))}
                </select>
              </label>
              <label>
                Input USD per million
                <input name="input" inputMode="decimal" required />
              </label>
              <label>
                Output USD per million
                <input name="output" inputMode="decimal" required />
              </label>
              <label>
                Price valid until (UTC)
                <input name="expiry" type="datetime-local" required />
              </label>
            </>
          )}
          <label>
            Gateway admin secret
            <input type="password" autoComplete="off" required name="secret" />
          </label>
          <button type="submit">Apply operator change</button>
        </fieldset>
      </form>
      <p role="status">{message}</p>
    </details>
  );
}

export function InvestigationControls({
  api,
  repoId,
  onChoice,
}: {
  api: ProductApi;
  repoId: string;
  onChoice: (value: Choice | null | undefined) => void;
}) {
  const [menu, setMenu] = useState<Menu>();
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [saved] = useState(loadSaved);
  const [connection, setConnection] = useState(saved.connection);
  const [model, setModel] = useState(saved.model);
  const [fields, setFields] = useState<Record<string, string>>(saved.fields);
  const targets = menu?.targets ?? [];
  const target = targets.find(
    (t) => t.connection === connection && t.model === model,
  );
  // No list means every ready repository is eligible (spec 030).
  const list = menu?.permitted_repo_ids;
  const allowed = list ? list.includes(repoId) : true;
  const controls = target ? menu?.settings_by_kind?.[target.kind] : undefined;
  function refresh() {
    onChoice(null);
    setMenu(undefined);
    setError("");
    setFields({});
    setConnection("");
    setModel("");
    setReload((r) => r + 1);
  }
  useEffect(() => {
    let current = true;
    onChoice(null);
    void api.investigationOptions(reload > 0).then((result) => {
      if (!current) return;
      if (result.ok) setMenu(result.data);
      else setError(result.error.message);
    });
    return () => {
      current = false;
    };
  }, [api, repoId, reload, onChoice]);
  useEffect(() => {
    save({ connection, model, fields });
  }, [connection, model, fields]);
  useEffect(() => {
    // A remembered model that is no longer offered is dropped, not shown blank.
    if (!menu || !connection) return;
    const offered = targets.some(
      (t) => t.connection === connection && (!model || t.model === model),
    );
    if (!offered) {
      setConnection("");
      setModel("");
      setFields({});
    }
  }, [menu, targets, connection, model]);
  useEffect(() => {
    if (menu?.fixture) {
      onChoice(undefined);
      return;
    }
    if (!target || !allowed || !controls) {
      onChoice(null);
      return;
    }
    const choice: Choice = { connection, model };
    for (const [key, value] of Object.entries(fields)) {
      if (!value) continue;
      const c = controls[key];
      if (key === "max_cost_usd") (choice.limits ??= {})[key] = value;
      else if (c)
        (choice[c.group] ??= {})[key] =
          c.type === "category" ? value : Number(value);
    }
    onChoice(choice);
  }, [menu, target, connection, model, controls, allowed, fields, onChoice]);
  if (menu?.fixture) return null;
  function set(key: string, value: string) {
    setFields((prev) => ({ ...prev, [key]: value }));
  }
  function field(key: string, c: Schemas["Control"]) {
    const maximum = Math.min(c.maximum ?? Infinity, c.ceiling ?? Infinity);
    const hint = c.default == null ? "Runtime default" : "Default " + c.default;
    return (
      <label key={key}>
        {labels[key] ?? key}
        {c.type === "category" ? (
          <select
            disabled={!!c.restriction}
            value={fields[key] ?? ""}
            onChange={(e) => set(key, e.target.value)}
          >
            <option value="">{hint}</option>
            {c.values?.map((v) => (
              <option key={v} value={v}>
                {v === "json" ? "JSON" : v === "native" ? "Native" : v}
              </option>
            ))}
          </select>
        ) : (
          <input
            form="investigation-question"
            type="number"
            step={c.type === "number" ? "any" : 1}
            disabled={!!c.restriction}
            min={c.minimum ?? undefined}
            max={isFinite(maximum) ? maximum : undefined}
            placeholder={hint}
            value={fields[key] ?? ""}
            onChange={(e) => set(key, e.target.value)}
          />
        )}
        <small>
          {c.restriction ?? (isFinite(maximum) ? "Maximum " + maximum : "")}
        </small>
      </label>
    );
  }
  return (
    <div className="model-controls">
      <button type="button" onClick={refresh}>
        Refresh models
      </button>
      {error ? (
        <p role="alert">{error} Ask is still available.</p>
      ) : !menu ? (
        <p>Loading models…</p>
      ) : (
        <>
          <p className="hint">
            Index ready ·{" "}
            {allowed
              ? "Repository eligible for Investigate"
              : "Not available: this deployment restricts Investigate to listed " +
                "repositories. The operator can change the list."}
          </p>
          {!targets.length && (
            <p>
              No approved models discovered. Check the connections and refresh.
            </p>
          )}
          <div className="invest-grid">
            <label>
              Investigation connection
              <select
                disabled={allowed === false}
                value={connection}
                onChange={(e) => {
                  setConnection(e.target.value);
                  setModel("");
                  setFields({});
                }}
              >
                <option value="">Choose connection</option>
                {Array.from(new Set(targets.map((t) => t.connection))).map(
                  (name) => (
                    <option value={name} key={name}>
                      {name === "near" ? "NEAR AI" : "Local Ollama"} · {name}
                    </option>
                  ),
                )}
              </select>
            </label>
            <label>
              Investigation model
              <select
                disabled={!connection || allowed === false}
                value={model}
                onChange={(e) => {
                  setModel(e.target.value);
                  setFields({});
                }}
              >
                <option value="">Choose model</option>
                {targets
                  .filter((t) => t.connection === connection)
                  .map((t) => (
                    <option key={t.model}>{t.model}</option>
                  ))}
              </select>
            </label>
            {controls?.action_mode &&
              field("action_mode", controls.action_mode)}
          </div>
          {target?.kind === "hosted" && (
            <p className="hint">
              Hosted inference sends evidence to NEAR AI and may incur charges.
            </p>
          )}
          {controls && (
            <details className="advanced">
              <summary>Run settings and limits</summary>
              <div className="invest-grid">
                {Object.entries(controls).map(([k, v]) =>
                  k === "action_mode" ? null : field(k, v),
                )}
                {menu.cost_budget && (
                  <label>
                    Money budget (USD)
                    <input
                      inputMode="decimal"
                      placeholder="Optional"
                      value={fields.max_cost_usd ?? ""}
                      onChange={(e) => set("max_cost_usd", e.target.value)}
                    />
                    <small>
                      Maximum{" "}
                      {menu.cost_budget.ceiling ?? menu.cost_budget.maximum}
                    </small>
                  </label>
                )}
              </div>
              <p className="hint">
                Blank values use runtime defaults. A money budget requires a
                valid declared price and does not cap the invoice. Set a token
                budget for token accounting and a money budget for USD
                accounting. The runtime reports neither without a budget.
              </p>
            </details>
          )}
        </>
      )}
      <Operator
        api={api}
        refresh={refresh}
        models={targets.filter((t) => t.kind === "hosted").map((t) => t.model)}
      />
    </div>
  );
}

export function RunDetails({
  execution: e,
}: {
  execution: Schemas["Execution"];
}) {
  const t = e.token_usage,
    c = e.cost;
  const missing = "Not reported";
  const duration =
    e.created_at && e.updated_at
      ? (Date.parse(e.updated_at) - Date.parse(e.created_at)) / 1000
      : null;
  return (
    <details className="effective">
      <summary>
        Run details · {e.gateway?.connection.split("/")[0] ?? missing} ·{" "}
        {e.gateway?.model ?? missing}
      </summary>
      {!t && !c && <p>Accounting is not reported without a budget.</p>}
      <p>Elapsed time (seconds) {duration ?? missing}</p>
      <dl>
        {Object.entries({
          ...e.effective?.limits,
          ...e.effective?.model_settings,
        }).map(([k, v]) => (
          <div key={k}>
            <dt>{labels[k] ?? k}</dt>
            <dd>{v ?? missing}</dd>
          </div>
        ))}
      </dl>
      <p>
        Provider-reported tokens · input {t?.reported?.prompt_tokens ?? missing}{" "}
        · output {t?.reported?.completion_tokens ?? missing}
      </p>
      <p>
        Token budget {t?.budget ?? missing} · estimated input{" "}
        {t?.estimated?.prompt_tokens ?? missing} · estimated output{" "}
        {t?.estimated?.completion_tokens ?? missing}
      </p>
      <p>
        USD budget {c?.budget ?? missing} · USD from reported usage{" "}
        {c?.charged_from_reported_usage ?? missing}
      </p>
      <p>
        Conservative token charge {t?.charged ?? missing} · remaining{" "}
        {t?.remaining ?? missing} · unknown calls {t?.unknown_calls ?? missing}
      </p>
      <p>
        Conservative USD charge {c?.charged ?? missing} · remaining{" "}
        {c?.remaining ?? missing}. Invoiced amount unknown.
      </p>
      {c?.price && (
        <p>
          Declared USD per million tokens · input {c.price.input_per_million} ·
          output {c.price.output_per_million} · valid until{" "}
          {c.price.valid_until}
        </p>
      )}
      {c?.exceeded && <p role="alert">The money budget was exceeded.</p>}
      {(t?.complete === true || c?.complete === true) && (
        <p>
          Reported completeness does not confirm actual consumption or billing.
        </p>
      )}
      {(t?.complete === false || c?.complete === false) && (
        <p role="alert">Accounting incomplete.</p>
      )}
    </details>
  );
}
