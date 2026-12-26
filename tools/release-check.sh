#!/usr/bin/env bash
#
# THE RELEASE CONTRACT. One command, everything, in order, stopping at the
# first failure.
#
#   ./tools/release-check.sh              everything
#   ./tools/release-check.sh --no-install skip the wheel and clean-install gates
#
# WHY THIS EXISTS. Until now the contract lived in .github/workflows/ci.yml, as
# a list of steps with the reasoning written beside them. That made the file
# excellent documentation and a poor contract: what a developer could prove
# locally was whatever they remembered to type, and what CI proved was
# something else. Two definitions of healthy is one too many.
#
#   If a release gate exists only in GitHub Actions, it does not exist.
#
# CI now prepares an interpreter and runs this. The reasoning that used to live
# in the workflow lives here, next to the command it justifies.
#
# NO SILENT SKIPS. A missing pwsh, a missing build module, a missing virtual
# environment: this stops and says which and how to get it. A partial green
# that looks complete is worse than a red.
set -Eeuo pipefail

cd "$(dirname "$0")/.."
ROOT="$PWD"
INSTALL_GATES=1
[[ "${1:-}" == "--no-install" ]] && INSTALL_GATES=0

red()   { printf '\033[31m%s\033[0m\n' "$*"; }
green() { printf '\033[32m%s\033[0m\n' "$*"; }
step()  { printf '\n\033[1m▸ %s\033[0m\n' "$*"; }
# WHAT A STEP IS DOING WHILE IT IS DOING IT. Several steps printed a heading
# and then nothing for minutes because the work underneath was redirected to
# /dev/null, which on a CI runner is indistinguishable from a hang - and the
# reader's only remedy was to wait and hope. A line per unit of work costs
# nothing and turns a silence into progress.
note()  { printf '  · %s\n' "$*"; }

TMP=""
cleanup() { local rc=$?; [[ -n "$TMP" ]] && rm -rf "$TMP"; exit $rc; }
trap cleanup EXIT

# ── 0. dependencies, all of them, before anything runs ───────────────────────
step "Dependencies"
PY="${PYTHON:-python3}"
MISSING=()
command -v "$PY" >/dev/null || MISSING+=("python3")
"$PY" -c "import m365_governance" 2>/dev/null || MISSING+=("the package: pip install -e .")
for m in ruff pytest coverage jsonschema yaml; do
  "$PY" -c "import $m" 2>/dev/null || MISSING+=("python -m $m: pip install -r requirements-dev.txt")
done
command -v m365g >/dev/null || MISSING+=("the console script: pip install -e .")
if [[ $INSTALL_GATES -eq 1 ]]; then
  "$PY" -c "import build" 2>/dev/null || MISSING+=("the build module: pip install build")
  command -v pwsh >/dev/null || MISSING+=("PowerShell: brew install --cask powershell, or apt install powershell")
fi

if [[ ${#MISSING[@]} -gt 0 ]]; then
  red "✗ this gate is missing dependencies:"
  printf '    - %s\n' "${MISSING[@]}"
  echo
  echo "  This gate does not skip steps. Install what is missing and run it again."
  echo "  To run the part that does not need them: ./tools/release-check.sh --no-install"
  exit 1
fi
green "  ✓ interpreter, package, dev tools$([[ $INSTALL_GATES -eq 1 ]] && echo ", build, pwsh")"

# ── 1. lint and format ───────────────────────────────────────────────────────
step "ruff check"
ruff check src tools tests

step "ruff format --check"
ruff format --check src tools tests

# ── 1b. the repository language ──────────────────────────────────────────────
# English only. Cheap, and it runs beside the other lint rather than at the end,
# because the cost of finding a whole document in the wrong language after the
# suite has run is the suite having run.
./tools/language-check.sh

# ── 2. every rule, all four layers ───────────────────────────────────────────
# No --rules: the packaged set is what an installed copy uses, so it is what
# gets validated. Passing the checkout's directory here is how the examples
# came to record an absolute local path in a public repository.
step "m365g validate"
m365g validate

# ── 3. the schemas are themselves valid ──────────────────────────────────────
step "Schemas are valid JSON Schema"
"$PY" - <<'PY'
import json, pathlib
from jsonschema import Draft202012Validator
n = 0
for p in sorted(pathlib.Path("src/m365_governance/data/schemas").glob("*.json")):
    Draft202012Validator.check_schema(json.loads(p.read_text()))
    n += 1
print(f"  ✓ {n} schemas")
PY

# ── 4. the suite, and no skips ───────────────────────────────────────────────
# A skipped test is a test nobody ran. -ra surfaces any; the check below
# refuses them.
step "pytest"
OUT="$(mktemp)"
pytest -q -ra --strict-markers | tee "$OUT"
if grep -qE '[0-9]+ skipped' "$OUT"; then
  rm -f "$OUT"
  red "✗ the suite contains skipped tests"
  exit 1
fi
rm -f "$OUT"

# ── 5. coverage, as a floor rather than a report nobody reads ────────────────
# Measured for the first time at 0.8.0 and found the bounded comparison at 86
# per cent: nearly the whole table published in ARCHITECTURE.md had never
# executed. A documented claim that nothing runs is a claim that drifts.
step "coverage"
# NOT REDIRECTED. `-q` already reduces pytest to one character per test, and
# those characters are the only sign the longest step in this gate is alive.
coverage run -m pytest -q
coverage report

# ── 6. the examples are current ──────────────────────────────────────────────
# An example in a README is read as a promise. A hand-edited one is a promise
# nobody is keeping: it stays plausible while the behaviour moves underneath.
step "tools/examples.py --check"
"$PY" tools/examples.py --check

# ── 7. every fixture evaluates ───────────────────────────────────────────────
step "Every fixture evaluates"
# Every workload, not one directory. The glob named `sharepoint` and would have
# gone on passing the day a second workload's fixtures arrived, which is the
# kind of green that means nothing was checked. Named rather than globbed: the
# other directories under fixtures hold assessments and comparisons, which are
# not evidence and are not evaluated.
FIXTURES=0
for f in src/m365_governance/data/fixtures/{sharepoint,entra}/*.json; do
  note "$(basename "$(dirname "$f")")/$(basename "$f")"
  m365g evaluate --evidence "$f" --format json > /dev/null
  FIXTURES=$((FIXTURES + 1))
done
echo "  ✓ $FIXTURES fixtures evaluated"

# ── 8. the collector holds no write path ─────────────────────────────────────
# What this proves is narrower than its name. It establishes that every file
# is analysable, that no command in it has a verb tools/read-only-surface.json
# names as mutating, on any surface, unless the collectors define it or the
# file names it as acting only on this machine, and that every REST call names
# -Method GET. tests/test_collector.py checks the same list by another method.
# The two kept lists of their own, of 7 and 15 verbs, and both matched only the
# PnP, Graph and SPO nouns, so neither would have seen Set-Mailbox in the
# Exchange collector. It runs nothing: a function can parse cleanly, pass this
# walk, and throw on its first line against a tenant, and a write reached
# through a variable is not seen. A floor under review, not a substitute for it.
if [[ $INSTALL_GATES -eq 1 ]]; then
  # Every file, not one path. Naming a single script was true while there was
  # a single script, and would have gone on passing — proving nothing about
  # nine tenths of the code — the moment the collector was split into modules.
  step "Collector is read-only"
  pwsh -NoProfile -Command '
    $root = "src/m365_governance/data/collectors"
    $floor = Get-Content -Raw "tools/read-only-surface.json" | ConvertFrom-Json
    $local = @($floor.local_commands.PSObject.Properties.Name)
    $files = Get-ChildItem -Path $root -Recurse -Include *.ps1, *.psm1
    if (-not $files) { Write-Error "no PowerShell found under $root"; exit 1 }
    $trees = @{}
    $defined = @{}
    foreach ($file in $files) {
        $errs = $null
        $ast = [System.Management.Automation.Language.Parser]::ParseFile(
            $file.FullName, [ref]$null, [ref]$errs)
        if ($errs) {
            $errs | ForEach-Object { Write-Error "$($file.Name): $($_.Message)" }
            exit 1
        }
        $trees[$file.FullName] = $ast
        $ast.FindAll({ param($n)
            $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true) |
                ForEach-Object { $defined[$_.Name] = $true }
    }
    foreach ($file in $files) {
        $commands = @($trees[$file.FullName].FindAll({ param($n)
            $n -is [System.Management.Automation.Language.CommandAst] }, $true))
        $writes = $commands | ForEach-Object { $_.GetCommandName() } | Where-Object {
            $_ -and (($_ -split "-", 2)[0] -in $floor.mutating_verbs) -and
            -not $defined[$_] -and ($_ -notin $local) } | Sort-Object -Unique
        if ($writes) {
            Write-Error "write path in $($file.Name): $writes"; exit 1
        }
        foreach ($call in @($commands | Where-Object { $_.GetCommandName() -in $floor.rest_commands })) {
            $elements = @($call.CommandElements)
            $method = $null
            for ($k = 1; $k -lt $elements.Count; $k++) {
                $e = $elements[$k]
                if ($e -is [System.Management.Automation.Language.CommandParameterAst] -and
                    $e.ParameterName -eq "Method") {
                    $arg = if ($e.Argument) { $e.Argument }
                           elseif ($k + 1 -lt $elements.Count) { $elements[$k + 1] }
                           else { $null }
                    if ($arg -is [System.Management.Automation.Language.StringConstantExpressionAst]) {
                        $method = $arg.Value
                    }
                }
            }
            if ($method -ne "GET") {
                Write-Error "a REST call in $($file.Name) does not name -Method GET: $($call.Extent.Text)"
                exit 1
            }
        }
    }
    Write-Host "  ✓ $($files.Count) files, no write path, every REST call a GET"'


  # The coverage matrix is derived, never maintained. This is what stops it
  # rotting: a rule, collector, fixture or article added without regenerating
  # fails here rather than leaving a document that quietly says otherwise.
  # THE ARTEFACT A CONSUMER PROVES IT CAN OPEN. Its digest is what a consumer
  # proof points at, so a release that changed it without saying so would
  # invalidate every proof naming the old one, silently.
  step "Reference bundle is what this engine produces"
  "$PY" tools/reference-bundle.py --check

  step "Product coverage matrix is current"
  "$PY" tools/coverage.py --check

  # ONE RULE AT A TIME, because the catalogue is about to grow and a catalogue
  # grows in the direction of whatever nobody measures. The matrix above says
  # how much of Microsoft 365 the product reaches; this says whether a rule
  # that exists is finished -- basis, source, evidence, the boundary of a pass,
  # and having been SEEN reaching every outcome it can reach.
  #
  # A RULE THAT HAS NEVER BEEN RUN AGAINST A TENANT FAILS THIS STEP, and there
  # is no exception list. The change that introduced the step says so and says
  # why: a list of rules excused from it existed for about an hour and was
  # removed, because that is how an absolute becomes a tolerance. This comment
  # said the opposite until it was read beside the tool it describes. Product
  # path readiness is the one that is reported and never enforced, because it
  # depends on work outside the rule.
  step "Every rule is RULE-READY, and the table is current"
  "$PY" tools/rule-readiness.py --check

  # WHAT IS COLLECTED, AND WHAT IS NOT. The map is generated from the capability
  # manifest and the candidate register, so a stale one is a document that
  # describes a product two commits ago while looking current.
  step "The capability map is current"
  "$PY" tools/capability-map.py --check

  # EVERY COMMAND, DESCRIBED FROM THE CONTRACTS IT IS MADE OF. A documentation
  # site reads this file instead of retyping it, so a stale one publishes a
  # command line that no longer exists.
  step "The command reference is current"
  "$PY" tools/command-reference.py --check

  # The register's Graph claims, put to the service's own schema. Anonymous, no
  # tenant, no identity. Offline it reports `not established` and fails rather
  # than passing quietly, because a check that could not run must never leave a
  # row looking verified.
  step "Every recorded Graph surface exists in the version claimed for it"
  "$PY" tools/graph-schema-check.py --check

  # What can be observed against what is observed. Regenerated so the gap is
  # measured on every release rather than remembered from the last time
  # somebody looked at a cmdlet list.
  # ── DISCOVERY. Every source goes stale, and none of them announces it to a
  # repository. This fails only when something the collector DEPENDS on has
  # disappeared; anything new is a candidate, and a candidate is somebody's
  # decision rather than a broken build.
  step "Nothing this product depends on has moved"
  "$PY" tools/discovery.py --check

  # Staleness only. Whether the output is valid C# is the CONSUMER's gate:
  # it has the compiler, and adding dotnet to this contract would make the
  # engine depend on a toolchain it never uses.
  step "The generated models match the schemas"
  "$PY" tools/generate-models.py --check

  # Every module loads on its own and exports what it declares. A refactor that
  # leaves a function behind passes every check above and fails here.
  step "Every module imports and exports what it declares"
  pwsh -NoProfile -Command '
    $dir = "src/m365_governance/data/collectors/powershell/sharepoint/modules"
    $exported = @{}
    foreach ($module in (Get-ChildItem "$dir/*.psm1")) {
        try { $loaded = Import-Module $module.FullName -Force -PassThru }
        catch { Write-Error "$($module.Name) does not import: $($_.Exception.Message)"; exit 1 }
        if (-not $loaded.ExportedFunctions.Count) {
            Write-Error "$($module.Name) exports nothing"; exit 1
        }
        foreach ($name in $loaded.ExportedFunctions.Keys) { $exported[$name] = $true }
    }
    $approved = (Get-Verb).Verb
    $unapproved = $exported.Keys | Where-Object { $approved -notcontains ($_ -split "-")[0] }
    if ($unapproved) { Write-Error "unapproved verb: $unapproved"; exit 1 }
    Write-Host "  ✓ $($exported.Count) functions exported, all approved verbs"'

  # The rules nobody remembers. Configured at the repository root so that a
  # suppression is a line in a reviewable file rather than an attribute buried
  # in a function.
  step "PSScriptAnalyzer"
  if (! pwsh -NoProfile -Command 'exit ([int](-not (Get-Module -ListAvailable PSScriptAnalyzer)))'); then
    echo "  PSScriptAnalyzer is not installed."
    echo "  Install-Module PSScriptAnalyzer -Scope CurrentUser"
    exit 1
  fi
  pwsh -NoProfile -Command '
    $found = Invoke-ScriptAnalyzer -Path "src/m365_governance/data/collectors" -Recurse `
        -Settings ./PSScriptAnalyzerSettings.psd1
    if ($found) {
        $found | Format-Table -AutoSize RuleName, Severity, ScriptName, Line, Message
        Write-Error "$($found.Count) findings"; exit 1
    }
    Write-Host "  ✓ clean"'
fi

# ── 9. the wheel, and what it carries ────────────────────────────────────────
# The gate that found the defect it exists to prevent, and the only kind that
# could have. Every other step runs from the repository root, so every other
# step agreed the product worked while `pip install` produced a command-line
# tool with none of its own rules, profiles, schemas or collector.
if [[ $INSTALL_GATES -eq 1 ]]; then
  TMP="$(mktemp -d)"

  step "Build the wheel"
  note "python -m build --wheel"
  "$PY" -m build --wheel -o "$TMP/dist" >/dev/null
  ls "$TMP/dist"/*.whl

  step "The wheel carries the product"
  "$PY" - "$TMP" <<'PY'
import glob, pathlib, sys, zipfile

# THE TREE, NOT A LIST OF DIRECTORIES SOMEBODY REMEMBERED.
#
# This counted five names -- rules, profiles, schemas, collectors, fixtures --
# and compared the tree only for PowerShell, because a glob naming .ps1 had
# once left every .psm1 out. The lesson was applied to the directory where it
# hurt and never generalised, so `data/live-proof.json` was introduced,
# shipped in no wheel, and `m365-governance capabilities` raised
# FileNotFoundError on every installed engine while this step printed a tick.
#
# A positive enumeration of an open set is a list somebody has to remember to
# extend. So the set is walked and the EXCLUSIONS are declared, with their
# reasons, in tests/test_distribution.py.
names = set(zipfile.ZipFile(glob.glob(f"{sys.argv[1]}/dist/*.whl")[0]).namelist())
data = pathlib.Path("src/m365_governance/data")

on_disk = {
    str(path.relative_to(data.parent.parent))
    for path in data.rglob("*")
    if path.is_file()
    and "__pycache__" not in path.parts
    and path.suffix != ".pyc"
}
absent = sorted(on_disk - names)
print(f"  {len(on_disk)} product files under data/, {len(absent)} missing")
if absent:
    sys.exit(
        "  ✗ the wheel does not carry: "
        + ", ".join(absent[:10])
        + (f" (and {len(absent) - 10} more)" if len(absent) > 10 else "")
    )

# The other direction. A wheel carrying this machine's bytecode cache is a
# wheel whose contents depend on who built it.
stowaways = sorted(n for n in names if "__pycache__" in n or n.endswith(".pyc"))
if stowaways:
    sys.exit(f"  ✗ the wheel carries build leftovers: {stowaways[:5]}")
PY

  step "Install into an empty environment and run from outside any checkout"
  note "creating an empty virtual environment"
  "$PY" -m venv "$TMP/env"
  note "installing the wheel into it"
  "$TMP/env/bin/pip" install --quiet "$TMP"/dist/*.whl
  mkdir -p "$TMP/empty"
  (
    cd "$TMP/empty"
    # BOTH ENTRY POINTS EXIST, AND THE DOCUMENTED ONE IS THE ONE EXERCISED.
    #
    # `m365g` is the command the README, the help and the site tell a person to
    # type; `m365-governance` is the compatibility alias for scripts written
    # before it. An alias that stops being installed breaks them silently, so
    # its presence is asserted here rather than assumed from a line in
    # pyproject.toml that nothing reads back.
    for entry in m365g m365-governance; do
      [[ -x "$TMP/env/bin/$entry" ]] || {
        echo "  ✗ the wheel installs no \`$entry\` console script"
        exit 1
      }
    done
    "$TMP/env/bin/m365-governance" --version > /dev/null
    note "both console scripts installed; the alias answers"
    G="$TMP/env/bin/m365g"
    note "doctor"
    "$G" doctor > doctor.txt
    note "list-rules"
    "$G" list-rules > /dev/null
    # EVERY COMMAND THAT MAKES A PRODUCT CLAIM RUNS HERE.
    #
    # This ran doctor, list-rules, validate, evaluate and a dry-run collect,
    # and `capabilities` -- the command publishing what this engine can observe
    # and how far each capability has been proven -- was not among them. It
    # raised FileNotFoundError on every installed engine for as long as the
    # register it reads was missing from the wheel, and nothing here noticed:
    # a command nobody runs is a file nobody misses.
    note "capabilities"
    "$G" capabilities > /dev/null
    "$G" capabilities --format json > /dev/null
    note "validate"
    "$G" validate > /dev/null
    FIXTURE=$("$TMP/env/bin/python" -c \
      'from m365_governance.resources import packaged; print(packaged("fixtures")/"sharepoint"/"list-over-limit.json")')
    note "evaluate, against a packaged fixture"
    "$G" evaluate --evidence "$FIXTURE" --format json > /dev/null
    note "collect --dry-run"
    "$G" collect sites --dry-run --tenant-url https://x-admin.sharepoint.com \
      --client-id 00000000-0000-0000-0000-000000000000 --output out.json > /dev/null

    # ── 10b. THE ARTEFACT A CONSUMER OPENS, WRITTEN BY THE INSTALLED ENGINE ──
    # The run documents used to exist only in memory: computed, wrapped in a run
    # set, rendered and dropped, which is why nothing in the world had ever
    # produced a folder the desktop product could open. This writes one HERE,
    # from the installed package, in a directory outside any checkout, and then
    # checks its shape and the contract it declares.
    #
    # `run --bundle` is the command; it needs a tenant, so what is exercised is
    # the same code path the command calls, through the installed package. Said
    # plainly rather than implied: this proves the artefact, not the collection.
    note "the bundle an independent consumer would open"
    "$TMP/env/bin/python" - "$TMP/empty/bundle" <<'BUNDLE'
import sys, types
from pathlib import Path
from m365_governance import bundling
from m365_governance.cli import _evaluate_all
from m365_governance.resources import packaged

fixtures = packaged("fixtures") / "sharepoint"
evidence = Path(sys.argv[1]).parent / "evidence-in"
evidence.mkdir(parents=True, exist_ok=True)
for name in ("list-over-limit.json", "site-activity-archived.json", "list-class-unknown.json"):
    (evidence / name).write_bytes((fixtures / name).read_bytes())

args = types.SimpleNamespace(evidence=evidence, rules=None, profile=None, format="markdown")
runs, documents = _evaluate_all(args)
bundling.write(Path(sys.argv[1]), runs, documents, "markdown")
print(f"    wrote {len(runs)} runs")
BUNDLE

    # THE SHAPE, AND THE CONTRACT IT DECLARES. The version is read from the
    # installed package rather than written here: a literal would keep passing
    # on the day the contract moved, which is the exact defect this whole
    # cascade exists to correct.
    "$TMP/env/bin/python" - "$TMP/empty/bundle" <<'SHAPE'
import glob, json, sys
from pathlib import Path
from m365_governance.resources import packaged

root = Path(sys.argv[1])
current = json.loads((packaged("schemas") / "run.schema.json").read_text(encoding="utf-8"))["$id"]

manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
folders = sorted(p for p in (root / "runs").iterdir() if p.is_dir())
if not folders:
    sys.exit("  x the bundle holds no runs")
if len(manifest["runs"]) != len(folders):
    sys.exit(f"  x the manifest points at {len(manifest['runs'])} runs and {len(folders)} exist")

for folder in folders:
    document = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    if document["$schema"] != current:
        sys.exit(f"  x {folder.name}/run.json declares {document['$schema']}, "
                 f"and this engine publishes {current}")
    if not (folder / "evidence").is_dir():
        sys.exit(f"  x {folder.name} carries no evidence")
    if not list(folder.glob("report.*")):
        sys.exit(f"  x {folder.name} carries no report")

print(f"    {len(folders)} runs, each with its document, its evidence and its report")
print(f"    every run declares {current}")
SHAPE

    # ── 11. nothing reaches back into the checkout ──────────────────────────
    if grep -q "$ROOT" doctor.txt; then
      red "  ✗ the installed product resolves a path inside the checkout"
      cat doctor.txt
      exit 1
    fi
    echo "  ✓ the product runs from outside, and every path stays inside the installation"
  )
fi

echo
green "════════════════════════════════════════════════════"
green " m365g passes the release contract."
green "════════════════════════════════════════════════════"
[[ $INSTALL_GATES -eq 1 ]] || red " (without the wheel and clean-install gates, which were skipped)"
