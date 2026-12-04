#!/usr/bin/env python3
"""Static checks for GitHub Actions workflows (offline; no actionlint needed).

Checks, per workflow file:
  * YAML parses; top-level 'on', 'jobs' and 'permissions' present
  * every job has runs-on (or uses: for reusable workflows) and steps
  * each step has exactly one of run/uses; 'uses' actions are pinned (@ref)
  * needs: names exist, no cycles
  * ${{ steps.X }} refer to an earlier step id in the same job
  * ${{ needs.X }} refer to a job listed in that job's needs
  * ${{ inputs.X }} / github.event.inputs.X exist in workflow_dispatch/workflow_call inputs
  * ${{ matrix.X }} exist in the job's strategy.matrix
  * every run: block is valid bash (bash -n, expressions replaced by a placeholder)
  * static upload-artifact names are unique within the workflow (v4 rejects duplicates)
  * repository paths named in run: blocks (tools/..., tests/..., ...) exist
Optional: --require-dispatch fails a workflow without workflow_dispatch.

Usage: check_workflows.py [--root DIR] [--require-dispatch] FILE...
Exit status 1 if any error was found.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

EXPR = re.compile(r"\$\{\{(.*?)\}\}", re.S)
PATH_PREFIXES = ("tests/", ".github/", "config/", "esphome/", "scripts/", "docs/")
PATH_TOKEN = re.compile(r"(?<![\w$./-])((?:%s)[\w./-]+)" % "|".join(re.escape(p) for p in PATH_PREFIXES))


class Report:
    def __init__(self, name: str):
        self.name = name
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def err(self, where: str, msg: str) -> None:
        self.errors.append(f"{self.name}: {where}: {msg}")

    def warn(self, where: str, msg: str) -> None:
        self.warnings.append(f"{self.name}: {where}: warning: {msg}")


def expressions(value) -> list[str]:
    out: list[str] = []
    if isinstance(value, str):
        out += [m.group(1) for m in EXPR.finditer(value)]
    elif isinstance(value, dict):
        for v in value.values():
            out += expressions(v)
    elif isinstance(value, list):
        for v in value:
            out += expressions(v)
    return out


def bare_if(value) -> list[str]:
    """'if:' may be written without ${{ }}."""
    if isinstance(value, str) and "${{" not in value:
        return [value]
    return expressions(value)


def check_bash(rep: Report, where: str, script: str) -> None:
    body = EXPR.sub("EXPR", script)
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as f:
        f.write(body)
        tmp = f.name
    try:
        r = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
        if r.returncode:
            rep.err(where, "bash syntax: " + r.stderr.strip().replace(tmp, "run"))
    finally:
        Path(tmp).unlink()


def find_cycle(needs: dict[str, list[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(n: str) -> list[str] | None:
        state[n] = 1
        stack.append(n)
        for m in needs.get(n, []):
            if state.get(m) == 1:
                return stack[stack.index(m):] + [m]
            if state.get(m) is None and m in needs:
                c = visit(m)
                if c:
                    return c
        stack.pop()
        state[n] = 2
        return None

    for n in needs:
        if state.get(n) is None:
            c = visit(n)
            if c:
                return c
    return None


def check_workflow(path: Path, root: Path, require_dispatch: bool) -> Report:
    rep = Report(str(path))
    try:
        doc = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        rep.err("yaml", str(e).replace("\n", " "))
        return rep
    if not isinstance(doc, dict):
        rep.err("yaml", "not a mapping")
        return rep
    on = doc.get("on", doc.get(True))  # PyYAML reads a bare 'on' key as True
    if on is None:
        rep.err("on", "missing trigger")
        on = {}
    if isinstance(on, str):
        on = {on: None}
    elif isinstance(on, list):
        on = {k: None for k in on}
    if require_dispatch and "workflow_dispatch" not in on:
        rep.err("on", "no workflow_dispatch trigger")
    if "permissions" not in doc:
        rep.warn("permissions", "no top-level permissions (token gets the repository default)")
    inputs: set[str] = set()
    for trig in ("workflow_dispatch", "workflow_call"):
        spec = on.get(trig) or {}
        if isinstance(spec, dict):
            inputs |= set((spec.get("inputs") or {}).keys())

    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        rep.err("jobs", "missing or empty")
        return rep

    needs_map: dict[str, list[str]] = {}
    artifact_names: dict[str, str] = {}
    for jname, job in jobs.items():
        where = f"jobs.{jname}"
        if not isinstance(job, dict):
            rep.err(where, "not a mapping")
            continue
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else list(needs or [])
        needs_map[jname] = needs
        for n in needs:
            if n not in jobs:
                rep.err(where, f"needs unknown job '{n}'")
        if "uses" in job:
            continue
        if "runs-on" not in job:
            rep.err(where, "no runs-on")
        steps = job.get("steps")
        if not isinstance(steps, list) or not steps:
            rep.err(where, "no steps")
            continue
        matrix = ((job.get("strategy") or {}).get("matrix")) or {}
        matrix_keys = set()
        if isinstance(matrix, dict):
            matrix_keys = {k for k in matrix if k not in ("include", "exclude")}
            for inc in matrix.get("include") or []:
                if isinstance(inc, dict):
                    matrix_keys |= set(inc)

        def check_refs(w: str, exprs: list[str], seen_ids: set[str]) -> None:
            for e in exprs:
                for m in re.finditer(r"\bsteps\.([A-Za-z_][\w-]*)", e):
                    if m.group(1) not in seen_ids:
                        rep.err(w, f"steps.{m.group(1)} is not an earlier step id in this job")
                for m in re.finditer(r"\bneeds\.([A-Za-z_][\w-]*)", e):
                    if m.group(1) not in needs:
                        rep.err(w, f"needs.{m.group(1)} is not in this job's needs")
                for m in re.finditer(r"(?:\binputs|github\.event\.inputs)\.([A-Za-z_][\w-]*)", e):
                    if m.group(1) not in inputs:
                        rep.err(w, f"input '{m.group(1)}' is not declared")
                for m in re.finditer(r"\bmatrix\.([A-Za-z_][\w-]*)", e):
                    if m.group(1) not in matrix_keys:
                        rep.err(w, f"matrix.{m.group(1)} is not in strategy.matrix")
                if e.count("(") != e.count(")"):
                    rep.err(w, f"unbalanced parentheses in expression '{e.strip()}'")

        all_ids = {s.get("id") for s in steps if isinstance(s, dict) and s.get("id")}
        job_level = {k: v for k, v in job.items() if k not in ("steps", "outputs")}
        check_refs(where, expressions(job_level) + bare_if(job.get("if")), set())
        # Job outputs are evaluated after the steps: any step id of the job.
        check_refs(f"{where}.outputs", expressions(job.get("outputs") or {}), all_ids)

        ids: set[str] = set()
        for i, step in enumerate(steps):
            sw = f"{where}.steps[{i}]" + (f" ({step.get('name')})" if isinstance(step, dict) and step.get("name") else "")
            if not isinstance(step, dict):
                rep.err(sw, "not a mapping")
                continue
            has_run, has_uses = "run" in step, "uses" in step
            if has_run == has_uses:
                rep.err(sw, "needs exactly one of run/uses")
            check_refs(sw, expressions(step) + bare_if(step.get("if")), ids)
            sid = step.get("id")
            if sid:
                if sid in ids:
                    rep.err(sw, f"duplicate step id '{sid}'")
                ids.add(sid)
            if has_uses:
                uses = str(step["uses"])
                if not uses.startswith(("./", "docker://")) and "@" not in uses:
                    rep.err(sw, f"action '{uses}' is not pinned to a ref")
                if uses.startswith("actions/upload-artifact@"):
                    name = str((step.get("with") or {}).get("name", "artifact"))
                    if "${{" not in name:
                        if name in artifact_names and not (step.get("with") or {}).get("overwrite"):
                            rep.err(sw, f"artifact name '{name}' already used by {artifact_names[name]}")
                        artifact_names[name] = sw
            if has_run:
                script = str(step["run"])
                shell = step.get("shell") or ((job.get("defaults") or {}).get("run") or {}).get("shell") \
                    or ((doc.get("defaults") or {}).get("run") or {}).get("shell") or "bash"
                if str(shell).startswith(("bash", "sh")):
                    check_bash(rep, sw, script)
                    if re.search(r"\|\s*tee\b", script) and not (
                        step.get("shell") or (job.get("defaults") or {}).get("run", {}).get("shell")
                        or (doc.get("defaults") or {}).get("run", {}).get("shell")
                        or "set -o pipefail" in script or "set -eo pipefail" in script
                        or "set -euo pipefail" in script
                    ):
                        rep.err(sw, "'| tee' without pipefail: the default shell (bash -e) ignores a failure before the pipe")
                plain = EXPR.sub("", script)
                for m in PATH_TOKEN.finditer(plain):
                    p = m.group(1).rstrip(".,;:)")
                    if any(ch in p for ch in "*?$") or p.endswith("/") or plain[m.end():m.end() + 1] in ("*", "?", "$", "{"):
                        continue  # glob or variable: not a literal path
                    wd = step.get("working-directory")
                    candidates = [root / p] + ([root / str(wd) / p] if wd else [])
                    if not any(c.exists() for c in candidates):
                        rep.warn(sw, f"path '{p}' named in run: does not exist in the repository")
    cyc = find_cycle(needs_map)
    if cyc:
        rep.err("jobs", "needs cycle: " + " -> ".join(cyc))
    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".", help="repository root (for path checks)")
    ap.add_argument("--require-dispatch", action="store_true")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    errors = 0
    for f in a.files:
        rep = check_workflow(Path(f), Path(a.root), a.require_dispatch)
        for w in rep.warnings:
            print(w)
        for e in rep.errors:
            print(e)
        errors += len(rep.errors)
        print(f"{f}: {'OK' if not rep.errors else f'{len(rep.errors)} error(s)'}"
              + (f", {len(rep.warnings)} warning(s)" if rep.warnings else ""))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
