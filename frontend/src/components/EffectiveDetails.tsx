import type { Schemas } from "../api/client";

type Effective = Schemas["EffectiveRecord"];

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

const show = (values: Record<string, unknown> | undefined) =>
  Object.entries(values ?? {})
    .map(([key, value]) => `${key}=${JSON.stringify(value)}`)
    .join(", ");

/** What actually ran for one answer, from the service's record: never a
 * credential or an address. Collapsed by default. */
export function EffectiveDetails({ effective }: { effective: Effective }) {
  const { capacity } = effective;
  const applied = show(effective.settings);
  const sent = show(effective.provider_params);
  return (
    <details className="effective">
      <summary>Execution details</summary>
      <ul className="meta">
        <li>
          Model <code>{effective.model}</code>
          {effective.requested_model !== effective.model
            ? ` (requested ${effective.requested_model})`
            : ""}
          {effective.endpoint ? `, endpoint ${effective.endpoint}` : ""} (
          {effective.kind}, route {effective.route})
        </li>
        <li>
          {effective.hosted
            ? "Hosted provider: the question and retrieved passages left this machine."
            : "Not hosted: the call stayed on a local endpoint."}
        </li>
        <li>{applied ? `Settings applied: ${applied}` : "No settings were changed."}</li>
        {sent ? <li>Sent to the provider: {sent}</li> : null}
        {effective.fallback_used ? (
          <li>
            The first choice failed and the answer fell back; attempted:{" "}
            {effective.attempted_models.join(", ")}.
          </li>
        ) : null}
        {capacity ? (
          <li>
            Evidence capacity: context window {capacity.window_tokens ?? "unknown"}{" "}
            tokens, {capacity.output_reserve_tokens ?? "unknown"} reserved for
            the answer; {plural(capacity.delivered_passage_count ?? 0, "passage")}{" "}
            delivered
            {capacity.evidence_allowance_bytes != null
              ? ` within an allowance of ${capacity.evidence_allowance_bytes} bytes`
              : ""}
            .
          </li>
        ) : null}
        {(capacity?.skipped_candidates ?? []).map((skipped) => (
          <li key={skipped.model}>
            Skipped: {skipped.model}: {skipped.reason}
          </li>
        ))}
        {(effective.capture_ids ?? []).map((id) => (
          <li key={id}>
            Capture record <code>{id}</code>
          </li>
        ))}
        {effective.capture_note ? <li>{effective.capture_note}</li> : null}
      </ul>
    </details>
  );
}
