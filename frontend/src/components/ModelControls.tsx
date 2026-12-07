import { useEffect, useState } from "react";
import type { Schemas } from "../api/client";
import type { ProductApi } from "../api/productApi";
import type { RequestState } from "../hooks/useRequest";
import {
  CUSTOM,
  placementOf,
  supportedFor,
  type AskChoice,
  type Models,
  type Placement,
} from "./askChoice";

type Catalog = Schemas["ModelCatalog"];

/**
 * Model and settings for one Ask. Nothing here is a gate: the model list is
 * advisory, any identifier can be typed, and a failed list or route check
 * leaves asking available.
 */
export function ModelControls({
  api,
  models,
  choice,
  onChange,
}: {
  api: ProductApi;
  models: RequestState<Models>;
  choice: AskChoice;
  onChange: (next: AskChoice) => void;
}) {
  const [opened, setOpened] = useState(false);
  const [catalogs, setCatalogs] = useState<Record<string, Catalog | null>>({});
  const data = models.status === "ok" ? models.data : null;

  useEffect(() => {
    if (!opened || !data) return;
    let current = true;
    for (const endpoint of data.endpoints.filter((e) => e.discoverable)) {
      void api.modelCatalog(endpoint.name).then((result) => {
        if (current) {
          setCatalogs((prev) => ({
            ...prev,
            [endpoint.name]: result.ok ? result.data : null,
          }));
        }
      });
    }
    return () => {
      current = false;
    };
  }, [opened, data, api]);

  const set = (patch: Partial<AskChoice>) => onChange({ ...choice, ...patch });
  const custom = !data || choice.selection === CUSTOM;
  const placement = placementOf(
    data ? choice : { ...choice, selection: CUSTOM },
    data,
  );

  async function checkRoute() {
    const text = choice.custom.trim();
    if (!text) return;
    const result = await api.resolveModel(text);
    set({ resolved: result.ok ? result.data : null });
  }

  return (
    <details
      className="model-controls"
      onToggle={(e) => setOpened((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>Model and settings</summary>
      {models.status === "loading" ? <p className="meta">Loading models…</p> : null}
      {models.status === "error" ? (
        <p className="meta">
          The model list is not available. Type a model identifier, or leave it
          empty to use the server default.
        </p>
      ) : null}
      {data ? (
        <label>
          Model{" "}
          <select
            value={choice.selection}
            onChange={(e) => set({ selection: e.target.value, resolved: null })}
          >
            <option value="">Server default ({data.default_alias})</option>
            {data.presets.map((preset) => (
              <option key={preset.alias} value={preset.alias}>
                {preset.alias} — {preset.model}
                {preset.hosted ? " (hosted)" : ""}
              </option>
            ))}
            {data.endpoints
              .filter((e) => catalogs[e.name]?.models?.length)
              .map((endpoint) => (
                <optgroup
                  key={endpoint.name}
                  label={`Discovered on ${endpoint.name}${
                    catalogs[endpoint.name]?.stale ? " (may be out of date)" : ""
                  }`}
                >
                  {catalogs[endpoint.name]!.models!.map((m) => (
                    <option key={m.value} value={m.value}>
                      {m.id}
                    </option>
                  ))}
                </optgroup>
              ))}
            <option value={CUSTOM}>Custom identifier…</option>
          </select>
        </label>
      ) : null}
      {custom ? (
        <p>
          <label>
            Custom model identifier{" "}
            <input
              value={choice.custom}
              placeholder="<endpoint>/<model> or provider/model"
              onChange={(e) =>
                set({ custom: e.target.value, resolved: null })
              }
            />
          </label>{" "}
          <button type="button" onClick={() => void checkRoute()}>
            Check route
          </button>
          {choice.resolved && choice.resolved.requested === choice.custom.trim() ? (
            <span className="meta">
              {" "}
              Routes to {choice.resolved.resolved_model} ({choice.resolved.kind}
              {choice.resolved.hosted ? ", hosted" : ", not hosted"})
            </span>
          ) : null}
          <span className="meta">
            {" "}
            Any identifier is accepted; it does not need to be listed or
            qualified.
          </span>
        </p>
      ) : null}
      {placement.hosted ? (
        <p className="notice">
          This model is hosted: your question and the retrieved code passages
          are sent to a hosted provider.
        </p>
      ) : null}
      {data ? (
        <AdvancedSettings
          data={data}
          kind={placement.kind}
          choice={choice}
          onChange={set}
        />
      ) : null}
      {data?.capture.per_request ? (
        <p>
          <label>
            <input
              type="checkbox"
              checked={choice.capture}
              onChange={(e) => set({ capture: e.target.checked })}
            />{" "}
            Capture this request (redacted provider call, for inspection)
          </label>
        </p>
      ) : null}
    </details>
  );
}

function AdvancedSettings({
  data,
  kind,
  choice,
  onChange,
}: {
  data: Models;
  kind: Placement["kind"];
  choice: AskChoice;
  onChange: (patch: Partial<AskChoice>) => void;
}) {
  const { supported, reasoning } = supportedFor(data, kind);
  const has = (name: string) => supported.includes(name);
  const limit = data.ask_capacity.max_tokens_limit;
  return (
    <details className="advanced">
      <summary>Advanced settings</summary>
      <p className="meta">
        {kind
          ? `Showing settings supported by ${kind} endpoints.`
          : "The route is not known yet, so only settings every kind supports are shown. Check the route to see more."}{" "}
        The context window is set by evidence capacity in Ask, so it cannot be
        chosen here. A max output tokens value you set is limited to {limit};
        if you set none, no output limit is sent unless the model has a
        verified capacity profile.
      </p>
      {has("temperature") ? (
        <p>
          <label>
            Temperature{" "}
            <input
              type="number"
              step="0.1"
              min={0}
              max={2}
              value={choice.temperature}
              onChange={(e) => onChange({ temperature: e.target.value })}
            />
          </label>
        </p>
      ) : null}
      {has("top_p") ? (
        <p>
          <label>
            Top P{" "}
            <input
              type="number"
              step="0.05"
              min={0}
              max={1}
              value={choice.topP}
              onChange={(e) => onChange({ topP: e.target.value })}
            />
          </label>
        </p>
      ) : null}
      {has("max_tokens") ? (
        <p>
          <label>
            Max output tokens{" "}
            <input
              type="number"
              min={1}
              max={limit}
              value={choice.maxTokens}
              onChange={(e) => onChange({ maxTokens: e.target.value })}
            />
          </label>
        </p>
      ) : null}
      {has("seed") ? (
        <p>
          <label>
            Seed{" "}
            <input
              type="number"
              step={1}
              value={choice.seed}
              onChange={(e) => onChange({ seed: e.target.value })}
            />
          </label>
        </p>
      ) : null}
      {has("stop") ? (
        <p>
          <label>
            Stop sequences (comma separated){" "}
            <input
              value={choice.stop}
              onChange={(e) => onChange({ stop: e.target.value })}
            />
          </label>
        </p>
      ) : null}
      {has("timeout_seconds") ? (
        <p>
          <label>
            Timeout (seconds){" "}
            <input
              type="number"
              min={1}
              max={data.bounds.timeout_seconds}
              value={choice.timeoutSeconds}
              onChange={(e) => onChange({ timeoutSeconds: e.target.value })}
            />
          </label>
        </p>
      ) : null}
      {has("reasoning") ? (
        <p>
          <label>
            Reasoning{" "}
            <select
              value={choice.reasoning}
              onChange={(e) => onChange({ reasoning: e.target.value })}
            >
              {reasoning.map((level) => (
                <option key={level} value={level}>
                  {level}
                </option>
              ))}
            </select>
          </label>
        </p>
      ) : null}
      {has("allow_fallback") ? (
        <p>
          <label>
            <input
              type="checkbox"
              checked={choice.allowFallback}
              onChange={(e) => onChange({ allowFallback: e.target.checked })}
            />{" "}
            Allow fallback to other models if this one fails
          </label>
        </p>
      ) : null}
    </details>
  );
}
