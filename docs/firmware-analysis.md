# Investigating firmware behavior

[Task selection](../AGENTS.md) · [Prior findings](research-record.md#previously-tested-dimming-controls) · [Test index](../research/README.md) · [Decompiler setup](../tools/aeon-decompiler/README.md)

Use this workflow for questions about how firmware behaves, including hidden OSD controls and DDC/CI requests on an unmodified monitor. Work offline unless the task explicitly includes device access. A settings write can persist even when the firmware image stays identical.

## Establish what is already known

1. Record the checkout, firmware variant, image hash and question. Separate the reference image from Dual, HDR Auto Fix and the version of the Windows selector. Read the relevant [research record](research-record.md), [test and fixture sources](../research/README.md), and any applicable version handoff. Look at the conditions in the tests, including skipped checks.
2. Search current files and history, including archived material. Use terms from the question, English aliases, firmware spellings, command values, RAM addresses and call sites. Also check relevant issues, linked projects and prior work supplied or identified by the requester when available. Record anything unavailable. Keep private evidence out of public logs.
3. Before running experiments, write down **previous result and source**, **failure or limitation**, and **the remaining question**. A user-reported previous test counts as prior work even if the original log is missing. An empty search only describes the sources searched. Repeat a test to reproduce a result, resolve a conflict, or isolate a specific difference. Name that difference.

For example, these searches cover several names for the same 27UD-10 questions. Add the exact sequence and values for the case at hand. Inspect matching commits with `git show`, including corrections to earlier claims.

```powershell
git rev-parse HEAD
$terms = '隐藏菜单|工厂菜单|降亮|HDR ?拦截|计时器清零|36a03a|36a2db|CheckFactory|FACTORY_MODE|BrunIn|BurnIn|EnergyMenu|HDRReset|DDC/?CI|VCP|3851fe|48418e|37d2de|38dd99|39532f|394fd4'
git grep -n -I -i -E $terms -- '*.md' '*.py' '*.cpp' '*.json'
git log --all -i --oneline -G $terms -- '*.md' '*.py' '*.cpp' '*.json'
```

**Example baseline.** Check [HDR gating by command](research-record.md#hdr-gating-by-vcp-command) with `python research/verify_vcp_gates.py`. Reproduce the entry rejection of `0x10` and the later color rejection with a successful reset for `0xEF` before interpreting `0x36A03A` in a new caller. The [same-preset replay](research-record.md#hdrreset-vcp-and-alternative-leads) already establishes a conditional reset. For a different VCP request, ask whether it reaches the same store with the preset, color settings and input held constant. Separate a new path from a new effect.

## Run the decompiler

Use Python 3.12 and PowerShell 7 at the repository root with the [native runtime](../tools/aeon-decompiler/README.md#运行环境) installed. The following check is specific to the **factory 27UD-10**. It uses a fresh directory and runs discovery without a symbol preset. It fails on a mismatched input, an unsuccessful export, missing evidence or a missing reference call. Keep the directory with the investigation. The last step writes `receipt.json` only after these checks pass.

```powershell
$ErrorActionPreference = 'Stop'
$run = "work/analysis-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $run | Out-Null
$img = 'research/reference/original-8m.bin'
$bin = "$run/runtime.bin"
$dec = 'tools/aeon-decompiler'
$rt = if ($env:AEON_RUNTIME) { $env:AEON_RUNTIME } else { "$dec/runtime" }
$revision = git rev-parse HEAD
if ($LASTEXITCODE) { throw 'Cannot identify checkout' }
$native = (Get-FileHash "$rt/decompile.exe").Hash
$source = (Get-FileHash $img).Hash
if ($source -ne 'aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc') {
    throw 'Unexpected factory image'
}
python tools/aeon-patchkit/mstar_patch_engine.py -i $img --runtime-out $bin
if ($LASTEXITCODE) { throw 'Runtime extraction failed' }
$runtime = (Get-FileHash $bin).Hash
if ($runtime -ne '8ad48510160590fbfce80f96da9030bad7d8aa61e150606281eb31f962728ea2') {
    throw 'Unexpected decoded runtime'
}
$export = @('-u', "$dec/aeon_export.py", '-i', $bin, '-o', "$run/full",
            '--base', '0x200000', '--workers', '6', '--strict')
python @export 2>&1 | Tee-Object -FilePath "$run/export.log"
$code = $LASTEXITCODE
if ($code) { throw "Decompiler failed. See $run/export.log" }
$files = @{}
foreach ($name in 'all_functions.c','functions_index.txt','xrefs.json') {
    if (!(Get-Item "$run/full/$name").Length) { throw "Empty $name" }
    $files[$name] = (Get-FileHash "$run/full/$name").Hash
}
$x = Get-Content -Raw "$run/full/xrefs.json" | ConvertFrom-Json -AsHashtable
if (!$x.scope.requested -or $x.scope.decompiled -ne $x.scope.requested -or
    $x.scope.requested -ne $x.scope.discovered) { throw 'Incomplete full export' }
if ($x.call_sites['0x003851FE'] -notcontains '0x0038190F') { throw 'Check timer call' }
if (!(Select-String "$run/full/functions_index.txt" -Pattern '^0x003851FE\s+OK\s' -Quiet)) {
    throw 'Timer function missing'
}
$call = python research/vendor/aeon/aeondis.py $bin 0x38190F 0x381913 0x200000
if ($LASTEXITCODE -or $call -notmatch 'b\.jal\s+0x3851fe$') { throw 'Unexpected timer instruction' }
[ordered]@{
    revision = $revision
    image_sha256 = $source
    runtime_sha256 = $runtime
    decompiler_sha256 = $native
    command = "python $export"
    exit_code = $code
    requested = $x.scope.requested
    decompiled = $x.scope.decompiled
    timer_call = $call
    output_sha256 = $files
} | ConvertTo-Json | Set-Content "$run/receipt.json"
Get-Content "$run/receipt.json"
```

The receipt documents an export and one reference call. Each claim still needs its own trace and test. The reference run at `c1c72a5` exported 5,981 of 5,981 discovered entries. Discovery is heuristic. Counts may change with the tool revision and cannot establish reachability. Inspect the relevant function bodies in `all_functions.c` and verify their status in `functions_index.txt`. Check the direct `b.jal` at `0x38190F` against `xrefs.json` and the disassembled bytes.

For a narrow question with known entry points, `--only` plus `--strict` is sufficient if it covers the claim. Check the requested entries individually and report the subset. The full-export equality check above applies only to a full run. Expand to a full export for an unknown path, a missing caller or conflicting results. For other builds use the correct [layout, base and RAM ranges](../AGENTS.md#command-template-for-a-compatible-flash-dump) and relocate each check.

## Trace and test the claim

- **Trace both directions.** Start at the input handler and work back from the observed effect. Include gating conditions, shared branches, stores and deferred saves. For indirect calls, resolve the table or registration slot, then observe the target with the relevant input. A missing direct call is inconclusive. See [how to interpret the export](../tools/aeon-decompiler/README.md#如何理解结果).
- **Keep the input sequence intact.** Compare an unchanged baseline, a positive control and a negative control. Start independent cases from fresh state. For multi-step cases preserve state between steps and log each transition. Record the entry point, skipped checks, modeled peripherals and modified RAM. Starting at a callback tests its effect only. Enter upstream to test whether a user action can reach it.
- **Measure the requested effect.** For this timer check the counter, gain, ramp and completion state, panel writes and next deadline after stopping refreshes. Track color, mode and persistent settings separately. A successful API call, unchanged readback or momentary full gain cannot establish a timer reset. Run `python research/verify_hdrreset.py --long` for the [documented baseline](research-record.md#hdrreset-vcp-and-alternative-leads). Its coverage ends at the modeled firmware boundary.
- **Keep scope explicit.** Distinguish a reset from disabling the timer, a key code from a physical button sequence, and a simulated panel write from measured luminance. For a patch request, also follow the [before and after checks](dual-verification-workflow.md). For analysis only, leave the image unchanged.

## Report checklist

Use a compact record for each investigation. Link to existing evidence instead of copying an old conclusion as a discovery.

| Required record | Include |
| --- | --- |
| Prior work | Sources and revision, known results, negative cases, the unresolved question and any inaccessible evidence. |
| Actual run | Input and runtime hashes, load address, tool revision, native decompiler identity, command, exit status, requested/successful counts, output locations and relevant entries. Label cached material separately. |
| Proof | Entry → conditions → call site or indirect target → effect. Give a disassembly check and a reproducible test with controls, side effects and limitations. |
| Verdict | Label each result as reproduced, corrected, additional evidence, or unresolved. State what changed relative to the prior work. Distinguish static inference, emulator observations and hardware measurements. |

If the native export fails, record the failure, try to fix the dependency or input, and continue independent checks. Leave the decompilation step incomplete until it passes. If a test cannot run, state exactly which claims remain untested. When updating documentation, amend the original discussion and its index together. Preserve negative results and the conditions behind corrections.
