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
          {effective.alias ? `, preset ${effective.alias}` : ""}
          {effective.endpoint ? `, endpoint ${effective.endpoint}` : ""} (
          {effective.kind}, route {effective.route})
        </li>
        <li>
          {effective.hosted
            ? "Hosted provider: the question and retrieved passages left this machine."
            : "Not hosted: the call stayed on a local machine."}
        </li>
        <li>{applied ? `Settings applied: ${applied}` : "No settings were changed."}</li>
        {sent ? <li>Sent to the provider: {sent}</li> : null}
        {effective.fallback_used ? (
          <li>
            The first choice failed and the answer fell back; attempted:{" "}
            {effective.attempted_models.join(", ")}.
          </li>
        ) : null}
        {capacity ? <CapacityLines capacity={capacity} /> : null}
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

/** Configured, measured and enforced values, kept apart: a value that was not
 * verified or not sent is said so, never shown as a number or a zero. */
function CapacityLines({
  capacity,
}: {
  capacity: NonNullable<Effective["capacity"]>;
}) {
  const { evidence, window, output } = capacity;
  return (
    <>
      <li>
        Evidence: {plural(evidence.delivered_passages, "passage")} delivered
        {evidence.delivered_bytes != null && evidence.budget_bytes != null
          ? ` (${evidence.delivered_bytes} of a ${evidence.budget_bytes}-byte budget` +
            (evidence.requested_bytes != null
              ? `; ${evidence.requested_bytes} requested)`
              : ")")
          : ""}
        .
      </li>
      <li>
        {window.tokens != null
          ? `Context window ${window.tokens} tokens, verified from ${window.basis}; ` +
            (window.enforced
              ? "sent to the provider."
              : "not sent to the provider.")
          : "Capacity admission is not verified for this model, so the context " +
            "window was not verified and none was sent; the provider used its own default."}
      </li>
      <li>
        {output.limit_enforced != null
          ? `Output limit ${output.limit_enforced} tokens, sent to the provider.`
          : "No output limit was sent."}
        {output.limit_enforced == null
          ? ` A reserve of ${output.reserve_tokens_configured} tokens is configured but not enforced for this model.`
          : ""}
      </li>
    </>
  );
}
