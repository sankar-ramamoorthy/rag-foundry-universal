# Reporting a security concern

If you suspect unintended source disclosure, leaked credentials, access to
another repository or a way around an approval check, **keep the details
private**. Do not post them in a public issue, pull request, commit, fork,
screenshot or CI log.

## Arrange a private channel

GitHub private vulnerability reporting was disabled when this guide was
written. Check the repository's [Security page](https://github.com/sankar-ramamoorthy/rag-foundry-universal/security)
in case that has changed. If **Report a vulnerability** appears, use that
private form.

Otherwise, follow [GitHub's reporting guidance](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately)
and [open an issue](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/new)
with only the following request, or equivalent wording.

> Could a maintainer provide a private channel for a security report?

That request is public. Leave out the affected component, impact and evidence.
Wait for the repository owner to confirm a private channel before sending
details. If you already have a verified private channel with the maintainer,
you can use it directly.

## What to include privately

- The affected revision or image tag, platform and relevant configuration
  choices, with private values removed.
- What you expected to be protected, what happened and who could be affected.
- A minimal example using synthetic data and systems you control. If you
  observed a problem accidentally, describe what you saw without repeating it.
- Any mitigations already taken and a way to follow up privately.

Do not send passwords, tokens, approval files, full environment dumps,
database exports or private source. A short redacted excerpt is usually
enough. If a real credential was exposed, revoke or rotate it with the
issuing provider and notify the affected operator promptly.

## Before sharing a reproduction

The default [Compose configuration](docker-compose.yml) publishes services on
loopback. The product API has no caller authentication. Keep those bindings
local and use a disposable checkout for a reproduction.

The [MCP approval record](mcp_server/README.md) controls the adapter's access
to an indexed generation. A hosted client can still transmit tool results to
its provider. Code and documents are unscreened for credentials, and
configuration screening can miss secrets. Use invented examples and a local
test environment. Avoid testing against other people's repositories or the
running deployment.

For ordinary bugs that can be described safely in public, see
[Contributing](CONTRIBUTING.md).
