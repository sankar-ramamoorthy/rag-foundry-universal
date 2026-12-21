/** Specs 024 (#430) and 025 (#547): wording for what a citation points at. A kind says what was
 * cited; no wording here says that a statement is confirmed. */

export type SourceKind =
  | "code"
  | "documentation"
  | "configuration"
  | "unclassified";

const KINDS: Readonly<Record<SourceKind, string>> = {
  code: "code",
  documentation: "documentation",
  configuration: "configuration",
  unclassified: "source type unknown",
};

export function sourceKindLabel(kind: SourceKind | null | undefined): string {
  return kind ? (KINDS[kind] ?? KINDS.unclassified) : "";
}

export type EvidenceBasis =
  | "documentation_only"
  | "configuration_only"
  | "documentation_and_configuration"
  | "code"
  | "code_and_documentation"
  | "code_and_configuration"
  | "code_documentation_and_configuration"
  | "unknown";

const BASES: Readonly<Record<EvidenceBasis, string>> = {
  documentation_only:
    "Documented: supported only by documentation, not confirmed in code.",
  configuration_only:
    "Configured: supported only by configuration, not confirmed in code.",
  documentation_and_configuration:
    "Supported only by documentation and configuration, not confirmed in code.",
  code: "Cites code.",
  code_and_documentation: "Cites code and documentation.",
  code_and_configuration: "Cites code and configuration.",
  code_documentation_and_configuration:
    "Cites code, documentation and configuration.",
  unknown: "Source type unknown.",
};

export function evidenceBasisLabel(
  basis: EvidenceBasis | null | undefined,
  evidenceCount: number,
): string {
  if (evidenceCount === 0) return "No cited evidence.";
  return basis ? (BASES[basis] ?? BASES.unknown) : "";
}

const WITHOUT_CODE: ReadonlySet<EvidenceBasis> = new Set([
  "documentation_only",
  "configuration_only",
  "documentation_and_configuration",
]);

/** The run-level warning, or "" when every finding with a basis cites code. */
export function unconfirmedSummary(
  bases: ReadonlyArray<EvidenceBasis | null | undefined>,
): string {
  const found = bases.filter((b): b is EvidenceBasis => !!b && WITHOUT_CODE.has(b));
  if (found.length === 0) return "";
  const rest = found.every((b) => b === "documentation_only")
    ? "rest on documentation only"
    : "cite no code";
  return `${found.length} of ${bases.length} findings ${rest}, not confirmed in code.`;
}
