// What the user chose for one Ask: model, settings, capture. Kept apart from
// the components so the rules (what is sent, what is shown) are testable and
// the panel stays small. Nothing here gates a choice: any identifier can be
// typed, and discovery or resolution failing never blocks asking.
import type { Schemas } from "../api/client";
import type { AskOptions } from "../api/productApi";

export type Models = Schemas["ProductModels"];
export type Kind = Schemas["ModelPreset"]["kind"];
export type Resolved = Schemas["ResolvedIdentifier"];
export type Reasoning = NonNullable<Schemas["GenerationSettings"]["reasoning"]>;

export const CUSTOM = "__custom__";

export interface AskChoice {
  /** "" = the server default; an alias; `<endpoint>/<model>`; or CUSTOM. */
  selection: string;
  custom: string;
  /** The route check for exactly the text in `custom`, if the user ran one. */
  resolved: Resolved | null;
  temperature: string;
  topP: string;
  maxTokens: string;
  seed: string;
  stop: string;
  timeoutSeconds: string;
  reasoning: string;
  allowFallback: boolean;
  capture: boolean;
}

export const initialChoice: AskChoice = {
  selection: "",
  custom: "",
  resolved: null,
  temperature: "",
  topP: "",
  maxTokens: "",
  seed: "",
  stop: "",
  timeoutSeconds: "",
  reasoning: "default",
  allowFallback: true,
  capture: false,
};

/** The identifier that will be sent, or undefined for the server default. */
export function modelOf(choice: AskChoice): string | undefined {
  if (choice.selection === CUSTOM) return choice.custom.trim() || undefined;
  return choice.selection || undefined;
}

/** Without a model list the user can still type an identifier. */
export function effectiveSelection(
  choice: AskChoice,
  models: Models | null,
): AskChoice {
  return models ? choice : { ...choice, selection: CUSTOM };
}

export interface Placement {
  kind: Kind | null;
  hosted: boolean | null;
}

/** Where the chosen identifier is served, as far as the contract says. */
export function placementOf(choice: AskChoice, models: Models | null): Placement {
  const model = modelOf(choice);
  if (choice.selection === CUSTOM) {
    const r = choice.resolved;
    return r && r.requested === model
      ? { kind: r.kind, hosted: r.hosted }
      : { kind: null, hosted: null };
  }
  if (!models) return { kind: null, hosted: null };
  const alias = model ?? models.default_alias;
  const preset = models.presets.find((p) => p.alias === alias);
  if (preset) return { kind: preset.kind, hosted: preset.hosted };
  const endpoint = models.endpoints.find((e) =>
    alias.startsWith(`${e.name}/`),
  );
  return endpoint
    ? { kind: endpoint.kind, hosted: endpoint.hosted }
    : { kind: null, hosted: null };
}

/** Settings the selected kind accepts; with the kind unknown, only those every
 * kind accepts, so nothing offered can be rejected for the kind. */
export function supportedFor(models: Models, kind: Kind | null) {
  const all = Object.values(models.kinds);
  const pick = (k: Kind | null) => {
    if (k && models.kinds[k]) return models.kinds[k]!;
    const first = all[0]!;
    return {
      supported: first.supported.filter((s) =>
        all.every((x) => x.supported.includes(s)),
      ),
      reasoning: first.reasoning.filter((r) =>
        all.every((x) => x.reasoning.includes(r)),
      ),
    };
  };
  return pick(kind);
}

const number = (text: string) => {
  const value = Number(text);
  return text.trim() !== "" && Number.isFinite(value) ? value : undefined;
};

/** What to send. Only fields the user set, and only those the kind supports.
 * `num_ctx` is never sent from Ask: evidence capacity governs the window. */
export function buildOptions(
  choice: AskChoice,
  models: Models | null,
): AskOptions | undefined {
  const effective = effectiveSelection(choice, models);
  const { kind } = placementOf(effective, models);
  const allowed = models
    ? new Set(supportedFor(models, kind).supported)
    : new Set<string>();
  const settings: Schemas["GenerationSettings"] = {};
  const put = <K extends keyof Schemas["GenerationSettings"]>(
    key: K,
    value: Schemas["GenerationSettings"][K] | undefined,
  ) => {
    if (value !== undefined && allowed.has(key)) settings[key] = value;
  };
  put("temperature", number(choice.temperature));
  put("top_p", number(choice.topP));
  put("max_tokens", number(choice.maxTokens));
  put("seed", number(choice.seed));
  put("timeout_seconds", number(choice.timeoutSeconds));
  const stop = choice.stop
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  put("stop", stop.length ? stop : undefined);
  put("reasoning", choice.reasoning === "default" ? undefined : (choice.reasoning as Reasoning));
  put("allow_fallback", choice.allowFallback ? undefined : false);

  const options: AskOptions = {};
  const model = modelOf(effective);
  if (model) options.model = model;
  if (Object.keys(settings).length > 0) options.settings = settings;
  if (choice.capture && models?.capture.per_request) options.capture = true;
  return Object.keys(options).length > 0 ? options : undefined;
}
