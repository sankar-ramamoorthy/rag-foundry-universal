---
title: "Check a Python call with the Foundry product API"
date: 2026-12-23
type: guide
status: complete
tags: [api, source-navigation, onboarding]
related:
  - "[Engineering review](/DOCS/engineering-review.md)"
  - "[Supported interface decision](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)"
  - "[OpenAPI contract](/frontend/openapi/product.openapi.json)"
---

# Check a Python call with the Foundry product API

**Does `run_demo()` call the `train_dog()` defined in `dogs.py`?**
Use the same [three-file repository](/shared/smoke_repo/) as the setup guides.
Find the definition, then inspect the import and the call in the caller's file.
The walkthrough uses only GET requests. Once the repository has been indexed,
these reads require no model, embedding request or MCP client.

## Before you start

Follow the [platform guide](/README.md#quick-start) and complete the example
ingestion. You can skip the question in Gradio. The application must be running
on this machine with the orchestrator at `http://127.0.0.1:8004`.
Keep its ports on loopback. The product API has no caller authentication.
The script prints repository names and source to your terminal. Use only a
repository you may inspect.

Without a running stack, follow the response examples below. They are
[contract fixtures](/frontend/fixtures/product/) for other repositories,
so their IDs and file names will differ from your installation.

## Follow the requests

All paths below start at `/v1/product/repos`. The [published OpenAPI
contract](/frontend/openapi/product.openapi.json) defines the parameters and
response schemas. These examples use product API 0.11.0.

| Request | What to carry forward | Example body |
| --- | --- | --- |
| `GET /v1/product/repos` | Choose the example by display name. Copy its `repo_id`, even if the checkout path is familiar. | [Repository list](/frontend/fixtures/product/repos_list.json) |
| `GET /{repo_id}/readiness` | Keep the ready `generation_id` for this investigation. A local checkout can have a null `commit_sha`. | [Ready without a Git commit](/frontend/fixtures/product/readiness_no_commit.json) |
| `GET /{repo_id}/files` | Pass that generation. Use returned paths and check `source_status` before reading. | [File page with continuation](/frontend/fixtures/product/files_ok.json) |
| `GET /{repo_id}/declarations` | Supply the generation and exact file path. Inspect `occurrences`, `coverage` and `reason`. | [Partial inventory](/frontend/fixtures/product/declarations_partial.json) |
| `GET /{repo_id}/source` | Supply the generation, path and an inclusive one-based line range. Inspect the returned text and effective line numbers. | [Part of a file](/frontend/fixtures/product/source_partial.json) |

A generation identifies an ingestion of one repository. Two ingestions of the
same Git commit can have different generation IDs. The ID checks freshness.
It cannot retrieve an old snapshot after a rebuild.

## Run the example

Save this block outside the repository as `check_call.py`. Run it with
`python3 check_call.py` on Linux or macOS, or `py -3 check_call.py` in
PowerShell with the Python launcher installed. The example uses only the
Python 3 standard library. It limits each listing to ten pages for this tiny
fixture. It stops with an error if that bound would hide unread results.

```python
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

base = "http://127.0.0.1:8004/v1/product/repos"
client = build_opener(ProxyHandler({}))


def get(route="", **params):
    url = base + route + ("?" + urlencode(params) if params else "")
    try:
        with client.open(url, timeout=20) as response:
            return json.load(response)
    except HTTPError as exc:
        error = json.load(exc)["error"]
        raise SystemExit(f"HTTP {exc.code} {error['code']}: {error['message']}")


repos = get()["repos"]
for item in repos:
    print(item["repo_id"], item["display_name"])
repo = input("Paste the bundled example's repo_id: ").strip()
if repo not in {item["repo_id"] for item in repos}:
    raise SystemExit("Choose a repository from the list.")

ready = get(f"/{repo}/readiness")
generation = ready["generation_id"]
print("Generation", generation, "commit", ready.get("commit_sha"))


def read(operation, **params):
    body = get(f"/{repo}/{operation}", generation_id=generation, **params)
    if (body["repo_id"], body["generation_id"]) != (repo, generation):
        raise SystemExit("Identity changed. Discard this run.")
    return body


def pages(operation, **filters):
    for _ in range(10):
        page = read(operation, limit=2, **filters)
        yield page
        cursor = page.get("next_cursor")
        if cursor is None:
            return
        filters["cursor"] = cursor
    raise SystemExit("Page limit reached. Results are incomplete.")


files = {}
for page in pages("files", pattern="**"):
    for item in page["files"]:
        files[item["path"]] = item["source_status"]
for path in ("dogs.py", "kennel.py"):
    if files.get(path) != "available":
        raise SystemExit(f"Check the example repository and source status for {path}.")

for page in pages("declarations", path="dogs.py"):
    print("Declaration coverage", page["coverage"], page["reason"])
    for item in page["occurrences"]:
        print(item["qualified_name"], item["start_line"], item["end_line"])

for path, end in (("dogs.py", 17), ("kennel.py", 6)):
    result = read("source", path=path, start_line=1, end_line=end)
    print(path, result["start_line"], result["end_line"])
    print(result["text"])
    for note in result["envelope"]["limitations"]:
        print(note)
```

## Check the answer

1. In [dogs.py](/shared/smoke_repo/dogs.py#L15), find the module-level
   `def train_dog():`. The function constructs a `Dog` and calls `speak()`.
2. In [kennel.py](/shared/smoke_repo/kennel.py#L1), check the import
   `from dogs import train_dog`. The body of `run_demo` contains
   `return train_dog()` on line 6.
3. This establishes the call as written in this example. Neither file records
   whether the function actually ran. A runtime substitution could also
   change the target. The [reverse trace example](/README.md#trace-your-first-call)
   checks the indexed edge through a separate orchestrator service route.
   That route is outside this generation-pinned product API walkthrough.

The example deliberately uses fixed ranges from the fixture so you can check
the source even if a declaration lacks line numbers. For other repositories,
use available ranges and the response's `next_start_line` for longer reads.
`returned_text_sha256` describes the returned text. A range may cover only
part of a file. Stored text can differ from checkout bytes after decoding
and newline normalization.

**Finishing the pages and covering the language are different questions.**
A null `next_cursor` ends the recorded list. A final page can still have
`coverage: partial`. Read its `scope` and `reason` before concluding a name
is missing. If the inventory is unavailable, use readable source or report
the gap. Preserve the same generation, path or pattern and other filters
when passing an opaque cursor back to the same operation.

## Recover from a failed request

Check `error.code` as well as the HTTP status. In particular, HTTP 503
can indicate either unavailability or a resource limit.

| Code | What to do |
| --- | --- |
| [`stale`](/frontend/fixtures/product/source_stale.json) | Discard the run, including pages already printed. Check readiness and restart with the new generation only if you may inspect it. |
| [`unavailable`](/frontend/fixtures/product/readiness_unavailable.json) | Check ingestion status. A missing source or unready graph says nothing about whether a symbol exists. |
| [`resource_limit`](/frontend/fixtures/product/source_resource_limit.json) | Read `error.details`. Reduce the page or range where applicable. A late range can still exceed the scan budget. |
| [`invalid_range`](/frontend/fixtures/product/source_invalid_range.json) | Start at 1 or later and keep the end at or after the start. |
| [`not_found`](/frontend/fixtures/product/source_not_found.json) or `invalid_request` | Check the repository, path, generation and filters. Use paths returned by the file listing. |

## Verification scope

The example was exercised against the product routes with simulated upstream
responses for the bundled files, including a generation change during paging.
This checks the client and response handling. A fresh deployment and ingestion
were outside that check. See the [route tests](/rag_orchestrator/tests/test_product_routes.py)
and the [engineering review](engineering-review.md) for further checks.
