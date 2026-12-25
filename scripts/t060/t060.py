"""Spec 030 T060: Foundry and the investigation runtime run together.

Test equipment, started by run.sh, which sets T060_WORK. See README.md.
"""

import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
WORK = Path(os.environ["T060_WORK"])
OUT = WORK / "out"
OLD_RUNTIME = os.environ.get("T060_OLD_TAG", "t060-old")
ORCH = "http://rag_orchestrator:8000/v1/product"
INGEST = "http://ingestion_service:8000/v1"
GATE = "http://investigation-gate:8080"
OPS = ("orient", "source/files", "source/read", "locate")
RESULTS: list = []
RESPONSES = OUT / "responses.jsonl"
STATE = OUT / "state.json"


def sh(script, check=True):
    p = subprocess.run(
        ["bash", "-c", f". {HARNESS}/env.sh; {script}"], capture_output=True, text=True
    )
    if check and p.returncode:
        raise RuntimeError(f"{script}\n{p.stdout}\n{p.stderr}")
    return p.stdout + p.stderr


def check(phase, name, ok, detail=""):
    RESULTS.append(
        {"phase": phase, "name": name, "ok": bool(ok), "detail": str(detail)[:600]}
    )
    print(
        ("PASS " if ok else "FAIL ")
        + f"[{phase}] {name}"
        + ("" if ok else f" :: {str(detail)[:600]}"),
        flush=True,
    )


HTTP = r"""
import json, sys, urllib.request, urllib.error, urllib.parse
a = json.loads(sys.stdin.read())
data, h = None, a.get("headers") or {}
if a.get("json") is not None:
    data = json.dumps(a["json"]).encode()
    h["Content-Type"] = "application/json"
if a.get("form") is not None:
    data = urllib.parse.urlencode(a["form"]).encode()
    h["Content-Type"] = "application/x-www-form-urlencoded"
r = urllib.request.Request(a["url"], data=data, headers=h, method=a["method"])
try:
    with urllib.request.urlopen(r, timeout=90) as x:
        s, b = x.status, x.read()
except urllib.error.HTTPError as e:
    s, b = e.code, e.read()
except Exception as e:
    s, b = 0, repr(e).encode()
print(json.dumps([s, b.decode("utf-8", "replace")]))
"""


def http(url, method="GET", ctr="t060-driver", **kw):
    p = subprocess.run(
        ["docker", "exec", "-i", ctr, "python", "-c", HTTP],
        input=json.dumps({"url": url, "method": method, **kw}),
        capture_output=True,
        text=True,
        check=True,
    )
    status, text = json.loads(p.stdout)
    if ctr == "t060-driver" and "/product/" in url:
        with RESPONSES.open("a") as f:
            f.write(json.dumps({"url": url, "status": status, "body": text}) + "\n")
    try:
        return status, json.loads(text)
    except ValueError:
        return status, text


def jsonl(name):
    path = OUT / name
    return (
        [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
    )


def wait(fn, seconds=120, step=1.0):
    end = time.time() + seconds
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    raise TimeoutError


def healthy(*names):
    for n in names:
        wait(
            lambda: "healthy"
            in sh(
                f"docker inspect -f '{{{{.State.Health.Status}}}}' {n}", check=False
            ).split(),
            240,
            2,
        )


def ingest(name, git=False, wait_done=True):
    form = {"git_url" if git else "local_path": f"/fixtures/{name}"}
    s, b = http(f"{INGEST}/ingest-repo", "POST", form=form)
    assert s == 202, (s, b)
    iid = b["ingestion_id"]

    def done():
        s, b = http(f"{INGEST}/ingest-repo/{iid}")
        return b if b.get("status") in ("completed", "failed") else None

    repo = str(uuid.uuid5(uuid.NAMESPACE_URL, f"/fixtures/{name}"))
    if wait_done:
        return repo, wait(done, 180)["status"]
    return repo, iid


def generation(repo):
    s, b = http(f"{ORCH}/repos/{repo}/readiness")
    return b.get("generation_id") if s == 200 else None


def submit(repo, tag="run", gen=None):
    body = {
        "generation_id": gen or generation(repo) or str(uuid.uuid4()),
        "question": f"Where is the marker? file=app.py {tag} T060[{uuid.uuid4().hex}]",
        "selection": {"connection": "mocklocal", "model": "mock-model:latest"},
    }
    return http(f"{ORCH}/repos/{repo}/investigations", "POST", json=body)


def finish(repo, run_id):
    def done():
        s, b = http(f"{ORCH}/repos/{repo}/investigations/{run_id}")
        return (s, b) if s != 200 or b.get("status") != "running" else None

    return wait(done, 150)


def reads_since(n):
    return jsonl("tap.jsonl")[n:]


def run(phase, repo, label, unrestricted):
    """One investigation from submission to citation, and the reads it sent."""
    mark = len(jsonl("tap.jsonl"))
    gen = generation(repo)
    s, b = submit(repo, label)
    if s != 200:
        check(phase, f"{label}: submission accepted", False, (s, b))
        return None
    run_id = b["run_id"]
    s, result = finish(repo, run_id)
    text = json.dumps(result)
    check(
        phase,
        f"{label}: run completed with a finding",
        s == 200
        and result.get("status") == "finished"
        and result.get("outcome") == "complete"
        and "Mock finding" in text,
        (s, result),
    )
    cites = sorted(set(re.findall(r'"citation_id": ?"([^"]+)"', text)))
    if not cites:
        cites = sorted(
            {
                c.get("citation_id") or c.get("id")
                for f in result.get("findings") or []
                for c in f.get("citations", [])
            }
            - {None}
        )
    ok = bool(cites)
    for c in cites:
        cs, cb = http(f"{ORCH}/repos/{repo}/investigations/{run_id}/citations/{c}")
        ok = (
            ok
            and cs == 200
            and cb.get("repo_id") == repo
            and cb.get("generation_id") == gen
            and "_marker" in cb.get("text", "")
        )
    check(
        phase,
        f"{label}: citations are from its own repository and generation",
        ok,
        (cites, result),
    )
    reads = reads_since(mark)
    ops = sorted({e["path"].split(f"{repo}/", 1)[-1].split("?")[0] for e in reads})
    check(phase, f"{label}: all four evidence reads made", ops == sorted(OPS), ops)
    passes = {e["pass"] for e in reads}
    carried = "runtime 0.12 sends none" if label.startswith("old") else None
    if carried:
        check(
            phase,
            f"{label}: the 0.12 runtime sends no pass",
            passes == {None},
            len(passes),
        )
    else:
        check(
            phase,
            f"{label}: every read carried the same pass",
            None not in passes and len(passes) == 1,
            [(e["path"], bool(e["pass"])) for e in reads],
        )
    prefix = "/v1/investigation-evidence/repos/" if unrestricted else "/v1/repos/"
    check(
        phase,
        f"{label}: reads forwarded to {prefix} and answered 200",
        reads
        and all(
            e["path"].startswith(prefix + repo) and e["status"] == 200 for e in reads
        ),
        [(e["path"], e["status"]) for e in reads],
    )
    return {
        "repo": repo,
        "gen": gen,
        "run_id": run_id,
        "pass": next(iter(passes), None),
        "t": time.time(),
    }


def gate_read(repo, op, pass_=None, gen=None, prefix="/v1/repos"):
    q = {
        "orient": "",
        "source/files": "pattern=*.py",
        "source/read": "path=app.py",
        "locate": "query=app.py",
    }[op]
    if gen and op != "orient":
        q += f"&generation_id={gen}"
    headers = {} if pass_ is None else {"X-Foundry-Evidence-Pass": pass_}
    return http(f"{GATE}{prefix}/{repo}/{op}?{q}", ctr="t060-probe", headers=headers)


def code(b):
    return b.get("error_code") if isinstance(b, dict) else b


def refusals(phase, a, b):
    """AC-03 and AC-07, from the investigation network with the runtime's passes."""
    forged = a["pass"].split(".")[0] + "." + "A" * 43
    for op in OPS:
        cases = [
            ("no pass", gate_read(a["repo"], op, gen=a["gen"]), 403),
            ("forged pass", gate_read(a["repo"], op, forged, a["gen"]), 403),
            (
                "another repository's pass",
                gate_read(a["repo"], op, b["pass"], a["gen"]),
                403,
            ),
            (
                "its pass on another repository",
                gate_read(b["repo"], op, a["pass"], b["gen"]),
                403,
            ),
        ]
        if op != "orient":
            cases.append(
                (
                    "another generation in the query",
                    gate_read(a["repo"], op, a["pass"], b["gen"]),
                    403,
                )
            )
        for label, (s, body), want in cases:
            check(
                phase,
                f"{op}: {label} refused",
                s == want and code(body) == "EVIDENCE_PASS_REFUSED",
                (s, body),
            )
        s, body = gate_read(a["repo"], op, a["pass"], a["gen"])
        check(phase, f"{op}: the right pass succeeds", s == 200, (s, body))
    s, body = gate_read(
        a["repo"], "orient", a["pass"], prefix="/v1/investigation-evidence/repos"
    )
    check(
        phase,
        "the pass-enforcing family cannot be named by the caller",
        s == 404 and code(body) != "EVIDENCE_PASS_REFUSED",
        (s, body),
    )


def save(**kw):
    data = json.loads(STATE.read_text()) if STATE.exists() else {}
    data.update(kw)
    STATE.write_text(json.dumps(data))


def load():
    return json.loads(STATE.read_text())


def policy(value):
    (WORK / "policy.env").write_text(f"PERIAGENT_REPO_IDS={value}\n")


def recreate(runtime="t060-new"):
    sh("rc down", check=False)
    sh("fc up -d --no-build --force-recreate investigation_gate")
    healthy("t060-gate")
    sh(f"PAV={runtime} rc up -d --no-build")

    def ready():
        s, b = http(f"{ORCH}/investigation-options?refresh=true")
        return b if s == 200 else None

    try:
        wait(ready, 60, 2)
    except TimeoutError:
        print(
            "options not ready:",
            http(f"{ORCH}/investigation-options?refresh=true"),
            flush=True,
        )


def submissions_delivered():
    return sh("docker logs t060-gate 2>/dev/null", check=False).count(
        "route=runtime.submit "
    )


def keep_logs(label):
    for name in (
        "t060-gate",
        "t060-runtime",
        "t060-orchestrator",
        "t060-llm",
        "t060-ingestion",
        "t060-vector",
        "t060-mock",
        "t060-tap",
        "t060-frontend",
    ):
        out = sh(f"docker logs {name} 2>&1", check=False)
        (OUT / f"log-{label}-{name}.txt").write_text(out)


def page(phase, name, mode, label):
    p = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--name",
            "t060-browser",
            "--network",
            "t060_ragnet",
            "-v",
            f"{HARNESS}:/mock:ro",
            "-v",
            f"{OUT}:/data",
            "t060-browser",
            "python",
            "/mock/page.py",
            name,
            mode,
        ],
        capture_output=True,
        text=True,
    )
    got = None
    if p.returncode == 0:
        got = json.loads(p.stdout.strip().splitlines()[-1])
    if mode == "open":
        ok = (
            got
            and got.get("finding_shown")
            and "eligible for Investigate" in got["status"]
        )
    else:
        ok = (
            got
            and "restricts Investigate" in got["status"]
            and got["connection_disabled"]
            and got["button_disabled"]
        )
    check(phase, label, ok, got or p.stderr[-600:])


def preflight(phase, label, expect, policy_file=True):
    args = [
        "python3",
        str(WORK / "foundry/scripts/investigation_preflight.py"),
        "--stage",
        "integrated",
        "--gate",
        "t060-gate",
        "--network",
        "t060-investigation",
        "--volume",
        "t060-gateway-token",
        "--runtime-project",
        "t060-runtime",
    ]
    if policy_file:
        args += ["--policy-file", str(WORK / "policy.env")]
    # the preflight judges the real topology: no probe on the network,
    # and the gate straight to the orchestrator
    sh(
        "docker network disconnect t060-investigation t060-probe && "
        "T060_UPSTREAM=http://rag_orchestrator:8000 "
        "fc up -d --no-build --no-deps --force-recreate investigation_gate"
    )
    healthy("t060-gate")
    p = subprocess.run(args, capture_output=True, text=True)
    sh(
        "fc up -d --no-build --no-deps --force-recreate investigation_gate && "
        "docker network connect t060-investigation t060-probe"
    )
    healthy("t060-gate")
    (OUT / f"preflight-{label.replace(' ', '-')}.txt").write_text(p.stdout + p.stderr)
    failed = [x.strip() for x in p.stdout.splitlines() if "FAIL" in x]
    check(
        phase,
        f"preflight {label}: exit {expect}",
        p.returncode == expect,
        (p.returncode, failed or (p.stdout + p.stderr)[-500:]),
    )


def phase_old_runtime():
    p = "old runtime + list"
    alpha, st = ingest("alpha")
    beta, st2 = ingest("beta")
    check(p, "two fixtures ingested", st == st2 == "completed", (st, st2))
    save(alpha=alpha, beta=beta)
    policy(alpha)
    recreate(OLD_RUNTIME)
    r = run(p, alpha, "old-alpha", unrestricted=False)
    before = submissions_delivered()
    s, b = submit(beta, "old-beta")
    check(
        p,
        "unlisted repository refused by the product API before the runtime",
        s >= 400 and submissions_delivered() == before,
        (s, b),
    )
    save(old_run=r)
    preflight(p, "old runtime with list", 0)
    keep_logs("old")


def phase_new_listed():
    p = "new runtime + list"
    st = load()
    alpha, beta = st["alpha"], st["beta"]
    recreate()
    a = run(p, alpha, "listed-alpha", unrestricted=False)
    s, b = http(f"{ORCH}/repos/{alpha}/investigations/{st['old_run']['run_id']}")
    check(
        p,
        "the earlier runtime's finished run stays readable",
        s == 200 and b.get("status") == "finished",
        (s, b),
    )
    before = submissions_delivered()
    s, b = submit(beta, "listed-beta")
    check(
        p,
        "unlisted: refused by the product API, nothing delivered to the runtime",
        s >= 400 and submissions_delivered() == before,
        (s, b),
    )
    mark = len(jsonl("tap.jsonl"))
    got = [gate_read(beta, op, a["pass"])[0] for op in OPS]
    check(
        p,
        "unlisted: every read refused by the gate with zero deliveries",
        got == [404] * 4 and len(jsonl("tap.jsonl")) == mark,
        got,
    )
    env = (WORK / "runtime.env").read_text()
    token = re.search(r"PERIAGENT_API_TOKEN=(\S+)", env).group(1)
    s, b = http(
        "http://periagent:8088/v1/investigations",
        "POST",
        ctr="t060-probe",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "t060-direct"},
        json={
            "repo_id": beta,
            "question": "x",
            "model_alias": "mocklocal/mock-model:latest",
            "llm_endpoint": "foundry",
        },
    )
    check(
        p,
        "unlisted: refused by the runtime itself",
        s == 422 and "repo_id" in json.dumps(b),
        (s, b),
    )
    s, body = gate_read(alpha, "orient")
    check(
        p,
        "listed repository needs no pass during the transition (D5, expected)",
        s == 200,
        (s, body),
    )
    s, b = http(f"{ORCH}/investigation-options?refresh=true")
    check(
        p,
        "options report the restriction",
        s == 200 and b.get("permitted_repo_ids") == [alpha],
        (s, b),
    )
    page(
        p,
        "beta",
        "excluded",
        "unlisted repository: the page says it is restricted and offers no run",
    )
    page(p, "alpha", "open", "listed repository investigated from the page")
    preflight(p, "new runtime with list", 0)
    keep_logs("listed")


def phase_unrestricted():
    p = "no list"
    st = load()
    alpha, beta = st["alpha"], st["beta"]
    policy("")
    recreate()
    s, b = http(f"{ORCH}/investigation-options?refresh=true")
    check(
        p,
        "options report no restriction",
        s == 200 and b.get("permitted_repo_ids") is None,
        (s, b),
    )
    a = run(p, alpha, "a-alpha", unrestricted=True)
    gamma, got = ingest("gamma")
    check(
        p, "a repository ingested after every service started", got == "completed", got
    )
    g = run(p, gamma, "a-gamma(new)", unrestricted=True)
    b_ = run(p, beta, "a-beta(never listed)", unrestricted=True)
    check(p, "each run had its own pass", len({a["pass"], b_["pass"], g["pass"]}) == 3)
    page(
        p,
        "gamma",
        "open",
        "a new repository investigated from the page with nothing restarted",
    )
    preflight(p, "no list", 0)
    preflight(p, "no list and no policy file", 0, policy_file=False)
    refusals(p, a, b_)
    save(pass_a=a, pass_b=b_, pass_g=g)

    # AC-06
    before = submissions_delivered()
    s, body = submit(str(uuid.uuid4()), "unknown")
    check(
        p,
        "unknown repository refused at submission",
        s >= 400 and submissions_delivered() == before,
        (s, body),
    )
    bad, got = ingest("does-not-exist", git=True)
    s, body = submit(bad, "failed")
    check(
        p,
        "failed repository refused at submission",
        got == "failed" and s >= 400 and submissions_delivered() == before,
        (got, s, body),
    )
    slow = WORK / "fixtures" / "slow"
    slow.mkdir(exist_ok=True)
    (slow / "app.py").write_text(
        '"""SLOWEMBED"""\n\n\ndef slow_marker():\n    return 1\n'
    )
    repo, iid = ingest("slow", wait_done=False)
    s, body = submit(repo, "building")
    s2, state = http(f"{INGEST}/ingest-repo/{iid}")
    check(
        p,
        "building repository refused at submission",
        state.get("status") not in ("completed", "failed")
        and s >= 400
        and submissions_delivered() == before,
        (state, s, body),
    )
    wait(
        lambda: http(f"{INGEST}/ingest-repo/{iid}")[1].get("status")
        in ("completed", "failed"),
        120,
    )

    # AC-05: re-ingestion while a run is between its reads
    mark = len(jsonl("tap.jsonl"))
    s, body = submit(gamma, "hold=k1@read_source")
    held = body["run_id"]
    wait(lambda: len(reads_since(mark)) >= 3, 60)
    held_pass = reads_since(mark)[0]["pass"]
    (WORK / "fixtures" / "gamma" / "extra.py").write_text(
        "def added():\n    return 2\n"
    )
    repo, got = ingest("gamma")
    check(
        p,
        "re-ingested with a new generation",
        got == "completed" and generation(gamma) != g["gen"],
        got,
    )

    # FR-030 while a worker is alive: not in any process's arguments or environment
    read_processes = (
        "for d in /proc/[0-9]*; do cat $d/cmdline $d/environ 2>/dev/null; echo; done"
    )
    procs = sh(
        f"docker exec t060-runtime sh -c '{read_processes}' | tr '\\0' '\\n'",
        check=False,
    )
    check(
        p,
        "worker alive: the pass is in no process arguments or environment",
        "periagent" in procs
        and held_pass not in procs
        and "evidence_pass" not in procs,
    )
    sh(
        "docker exec t060-mock python -c \"import urllib.request;urllib.request.urlopen('http://127.0.0.1:11434/release/k1')\""
    )
    s, body = finish(gamma, held)
    last = reads_since(mark)[-1]
    check(
        p,
        "the held run's next read answered GENERATION_MISMATCH",
        last["status"] == 409 and "GENERATION_MISMATCH" in last["response"],
        (last["status"], last["response"]),
    )
    check(
        p,
        "the held run ended stale",
        "stale" in json.dumps(body).lower() or "re-index" in json.dumps(body).lower(),
        (s, body),
    )
    for op in OPS:
        s, body = gate_read(gamma, op, g["pass"])
        check(
            p,
            f"{op}: a pass from before the re-ingestion answers GENERATION_MISMATCH",
            s == 409 and code(body) == "GENERATION_MISMATCH",
            (s, body),
        )
    run(p, gamma, "a-gamma(new generation)", unrestricted=True)

    # AC-04: deletion, held pass and mid-run
    mark = len(jsonl("tap.jsonl"))
    s, body = submit(beta, "hold=k2@read_source")
    held = body["run_id"]
    wait(lambda: len(reads_since(mark)) >= 3, 60)
    s, body = http(f"{INGEST}/repos/{beta}", "DELETE")
    check(p, "repository deleted", s == 200, (s, body))
    sh(
        "docker exec t060-mock python -c \"import urllib.request;urllib.request.urlopen('http://127.0.0.1:11434/release/k2')\""
    )
    s, body = finish(beta, held)
    last = reads_since(mark)[-1]
    check(
        p,
        "the held run's next read refused after deletion",
        last["status"] == 404 and "GENERATION_UNAVAILABLE" in last["response"],
        (last["status"], last["response"]),
    )
    print("    run after deletion shows:", json.dumps(body)[:500])
    for op in OPS:
        s, body = gate_read(beta, op, b_["pass"])
        check(
            p,
            f"{op}: a held pass is refused after deletion",
            s == 404 and code(body) == "GENERATION_UNAVAILABLE",
            (s, body),
        )
    before = submissions_delivered()
    s, body = submit(beta, "deleted", gen=b_["gen"])
    check(
        p,
        "deleted repository refused before the runtime is contacted",
        s >= 400 and submissions_delivered() == before,
        (s, body),
    )

    # AC-09
    sh("fc restart investigation_gate rag_orchestrator && rc restart periagent")
    healthy("t060-gate", "t060-orchestrator")
    wait(lambda: http(f"{ORCH}/investigation-options?refresh=true")[0] == 200, 90, 2)
    delta, got = ingest("delta")
    run(p, delta, "after-restart(new)", unrestricted=True)
    s, body = http(f"{ORCH}/repos/{alpha}/investigations/{a['run_id']}")
    check(
        p,
        "after restart: the finished run is still readable",
        s == 200 and body.get("status") == "finished",
        (s, body),
    )

    # AC-12
    sh("rc stop periagent")
    s, body = submit(alpha, "runtime-down")
    check(
        p,
        "runtime stopped: the failure names the service, not eligibility",
        s == 503 and "permitted" not in json.dumps(body),
        (s, body),
    )
    print("    runtime stopped:", s, body)
    sh("rc start periagent")
    wait(lambda: http(f"{ORCH}/investigation-options?refresh=true")[0] == 200, 90, 2)
    keep_logs("nolist")


def phase_no_model():
    p = "no list"
    alpha = load()["alpha"]
    wait(
        lambda: http(f"{ORCH}/investigation-options?refresh=true")[1].get("targets"),
        90,
        2,
    )
    gen = generation(alpha)
    sh("docker stop t060-mock")
    try:
        s, body = submit(alpha, "no-model-cached", gen=gen)
        if s == 200:
            s, body = finish(alpha, body["run_id"])
        text = json.dumps(body).lower()
        check(
            p,
            "model host down, list cached: the run names the model, not eligibility",
            "model" in str(body.get("stop_reason", "")) + str(body.get("error", ""))
            and "permitted" not in text
            and "restrict" not in text,
            (s, body),
        )
        print(
            "    cached list:",
            s,
            {
                k: body.get(k)
                for k in ("status", "outcome", "stop_reason", "failure_code", "error")
            },
        )
        s, opts = http(f"{ORCH}/investigation-options?refresh=true")
        delivered = submissions_delivered()
        s, body = submit(alpha, "no-model-refreshed", gen=gen)
        check(
            p,
            "model host down, refreshed: refused naming the model, runtime not asked",
            s >= 400
            and "model" in json.dumps(body).lower()
            and "permitted" not in json.dumps(body).lower()
            and submissions_delivered() == delivered,
            (s, body, opts),
        )
        print("    refreshed list:", s, body)
    finally:
        sh("docker start t060-mock")
    wait(
        lambda: http(f"{ORCH}/investigation-options?refresh=true")[1].get("targets"),
        90,
        2,
    )


def phase_expiry():
    p = "no list"
    st = load()
    a = st["pass_a"]
    time.sleep(max(0, a["t"] + 365 - time.time()))
    for op in OPS:
        s, body = gate_read(a["repo"], op, a["pass"], a["gen"])
        check(
            p,
            f"{op}: a finished run's pass stops working at expiry",
            s == 403 and code(body) == "EVIDENCE_PASS_REFUSED",
            (s, body),
        )


def phase_mixed_and_rollback():
    st = load()
    alpha = st["alpha"]
    p = "new gate + old orchestrator, no list"
    sh(
        "T060_ORCH_IMAGE=t060-orchestrator-old:synced "
        "fc up -d --no-build --no-deps --force-recreate rag_orchestrator"
    )
    healthy("t060-orchestrator")
    got = [gate_read(alpha, op)[0] for op in OPS] + [
        gate_read(alpha, op, st["pass_a"]["pass"])[0] for op in OPS
    ]
    check(p, "every evidence read fails closed", got == [404] * 8, got)
    before = submissions_delivered()
    s, body = submit(alpha, "old-orchestrator")
    check(
        p,
        "a submission is refused (the old adapter does not accept 0.13)",
        s >= 400 and submissions_delivered() == before,
        (s, body),
    )
    keep_logs("mixed")
    sh("fc up -d --no-build --no-deps --force-recreate rag_orchestrator")
    healthy("t060-orchestrator")

    p = "rollback: list restored"
    policy(alpha)
    recreate()
    run(p, alpha, "rollback-new-runtime", unrestricted=False)
    recreate(OLD_RUNTIME)
    run(p, alpha, "old-rollback-runtime", unrestricted=False)
    s, body = http(f"{ORCH}/repos/{alpha}/investigations/{st['pass_a']['run_id']}")
    check(
        p,
        "a run made by the new runtime is readable on the old one",
        s == 200 and body.get("status") == "finished",
        (s, body),
    )
    keep_logs("rollback")


def phase_canary():
    p = "confidentiality"
    alpha = load()["alpha"]
    policy("")
    recreate()
    r = run(p, alpha, "last-no-list", unrestricted=True)
    for op in OPS:
        gate_read(alpha, op, r["pass"], r["gen"])
    gate_read(alpha, "source/read", r["pass"], str(uuid.uuid4()))
    passes = sorted({e["pass"] for e in jsonl("tap.jsonl") if e["pass"]})
    needles = [part for x in passes for part in (x, *x.split("."))]
    copy = (
        "rm -rf /o/runtime-state && cp -r /s /o/runtime-state && "
        "chmod -R a+rX /o/runtime-state"
    )
    sh(
        "docker run --rm --network none -v t060-runtime_state:/s:ro "
        f"-v {OUT}:/o python:3.12-alpine sh -c '{copy}'"
    )
    sh(f"docker exec t060-db pg_dump -U ingestion_user ingestion_db > {OUT}/db.sql")
    keep_logs("final")
    groups = {
        "gate, orchestrator, runtime and other service logs": [
            f for f in OUT.glob("log-*") if "t060-tap" not in f.name
        ],
        "product responses": [RESPONSES],
        "requests the mock model received": [OUT / "model_requests.jsonl"],
        "the runtime's state volume (run records)": [
            f for f in (OUT / "runtime-state").rglob("*") if f.is_file()
        ],
        "the Foundry database dump": [OUT / "db.sql"],
    }
    print(f"    searching for {len(passes)} real passes (whole, payload and MAC)")
    check(
        p,
        "control: the search does find the passes in the test tap's own file",
        any(n.encode() in (OUT / "tap.jsonl").read_bytes() for n in needles),
    )
    check(
        p,
        "control: the gate log holds this run's submission and reads",
        "route=runtime.submit " in (OUT / "log-final-t060-gate.txt").read_text()
        and "route=evidence.source_read "
        in (OUT / "log-final-t060-gate.txt").read_text(),
    )
    state = b"".join(
        f.read_bytes() for f in (OUT / "runtime-state").rglob("*") if f.is_file()
    )
    check(
        p,
        "control: the runtime's records are readable and hold this run",
        r["run_id"] and r["repo"].encode() in state and b"Mock finding" in state,
    )
    for label, files in groups.items():
        blobs = [f.read_bytes() for f in files]
        hits = [
            f.name
            for f, blob in zip(files, blobs)
            if any(n.encode() in blob for n in needles)
        ]
        check(
            p,
            f"no pass in {label} ({len(files)} files, {sum(map(len, blobs))} bytes)",
            passes and sum(map(len, blobs)) > 0 and not hits,
            hits,
        )


if __name__ == "__main__":
    failed = 0
    for name in sys.argv[1:]:
        globals()["phase_" + name]()
        with (OUT / "results.jsonl").open("a") as f:
            for r in RESULTS:
                f.write(json.dumps(r) + "\n")
        print(
            f"== {name}: {sum(r['ok'] for r in RESULTS)} passed, "
            f"{sum(not r['ok'] for r in RESULTS)} failed",
            flush=True,
        )
        failed += sum(not r["ok"] for r in RESULTS)
        RESULTS.clear()
    sys.exit(1 if failed else 0)
