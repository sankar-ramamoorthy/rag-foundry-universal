/** Spec 024 (#430): wording for what a citation points at. A kind says what was
 * cited; no wording here says that a statement is confirmed. */

export type SourceKind = "code" | "documentation" | "unclassified";

const KINDS: Readonly<Record<SourceKind, string>> = {
  code: "code",
  documentation: "documentation",
  unclassified: "source type unknown",
};

export function sourceKindLabel(kind: SourceKind | null | undefined): string {
  return kind ? (KINDS[kind] ?? KINDS.unclassified) : "";
}

export type EvidenceBasis =
  | "documentation_only"
  | "code"
  | "code_and_documentation"
  | "unknown";

const BASES: Readonly<Record<EvidenceBasis, string>> = {
  documentation_only:
    "Documented: supported only by documentation, not confirmed in code.",
  code: "Cites code.",
  code_and_documentation: "Cites code and documentation.",
  unknown: "Source type unknown.",
};

export function evidenceBasisLabel(
  basis: EvidenceBasis | null | undefined,
  evidenceCount: number,
): string {
  if (evidenceCount === 0) return "No cited evidence.";
  return basis ? (BASES[basis] ?? BASES.unknown) : "";
}
