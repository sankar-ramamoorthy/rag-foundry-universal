# Data model: spec 024

No stored data changes. Both values are computed when a response is built.

## Source kind

| Value | Doc types | Suffixes (only when no doc type is known) |
|---|---|---|
| `code` | python, typescript, javascript, rust, java source | `.py .ts .tsx .js .jsx .mjs .cjs .rs .java` |
| `documentation` | `markdown_module`, `markdown_section` | `.md` |
| `unclassified` | anything else | anything else, or no path |

## Evidence basis of a finding

| Kinds among its evidence | Basis |
|---|---|
| code and documentation | `code_and_documentation` |
| code, no documentation | `code` |
| documentation only | `documentation_only` |
| no evidence, only unclassified, or documentation with unclassified | `unknown` |
