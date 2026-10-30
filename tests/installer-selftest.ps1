<# Tests the native-command guard and installer flow with isolated fake external tools.
   No real installation, downloads or junction operations.
   Run: pwsh -NoProfile -File tests/installer-selftest.ps1
#>
$ErrorActionPreference = 'Stop'
$path = Join-Path $PSScriptRoot '..\install.ps1'
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw "installer syntax error: $errors" }
$guard = $ast.Find({ param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $node.Name -eq 'Invoke-CheckedNative'
}, $true)
if (-not $guard) { throw 'missing native-command guard' }
# Load just the guard, never dot-source the installer (which writes to user directories).
. ([scriptblock]::Create($guard.Extent.Text))
$engine = (Get-Process -Id $PID).Path
$output = @(Invoke-CheckedNative $engine @('-NoProfile', '-Command', "Write-Output 'native-ok'; exit 0"))
if ($output.Count -ne 1 -or $output[0] -ne 'native-ok') { throw 'successful stdout was not preserved' }
Write-Host 'PASS successful native command preserves stdout'
$reachedSuccess = $false
$caught = $false
try {
    Invoke-CheckedNative $engine @('-NoProfile', '-Command', 'exit 7')
    $reachedSuccess = $true
} catch {
    if ($_.Exception.Message -notmatch 'exit 7') { throw }
    $caught = $true
}
if (-not $caught -or $reachedSuccess) { throw 'native failure reached success path' }
Write-Host 'PASS native failure throws before success path'
$caught = $false
try { Invoke-CheckedNative 'ub-mode-kit-command-that-does-not-exist' @() }
catch { $caught = $true }
if (-not $caught) { throw 'missing executable was accepted' }
Write-Host 'PASS missing executable stops execution'
$direct = $ast.FindAll({ param($node)
    if ($node -isnot [System.Management.Automation.Language.CommandAst]) { return $false }
    $first = $node.CommandElements[0].Extent.Text
    $native = $node.GetCommandName() -in @('git', 'python', 'cmd') -or $first -in @('$py', '$Command')
    if (-not $native) { return $false }
    $parent = $node.Parent
    while ($parent) {
        if ($parent -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $parent.Name -eq 'Invoke-CheckedNative') { return $false }
        $parent = $parent.Parent
    }
    return $true
}, $true)
if ($direct.Count) { throw "unguarded native invocation: $($direct.Extent.Text -join '; ')" }
Write-Host 'PASS known installer native invocations use the guard'

# Exercise the actual installer through all git failure points without cloning anything.
# A fake git sets the same LASTEXITCODE a failed native process would set.
$temp = Join-Path ([IO.Path]::GetTempPath()) ('ub installer ' + [guid]::NewGuid())
$global:InstallerGitCalls = [System.Collections.Generic.List[string]]::new()
function global:git {
    $global:InstallerGitCalls.Add(($args -join ' '))
    $global:LASTEXITCODE = if ($global:InstallerGitCalls.Count -ge $global:InstallerFailAt) { 7 } else { 0 }
}
function global:python { throw 'unexpected venv creation after injected git failure' }
try {
    foreach ($failAt in @(1, 2, 3, 4, 13, 14, 15, 16)) {
        $global:InstallerGitCalls.Clear()
        $global:InstallerFailAt = $failAt
        $script:failureObserved = $false
        $messages = @(& {
            try { & $path -Root (Join-Path $temp "root $failAt") -Skills (Join-Path $temp "skills $failAt") }
            catch {
                if ($_.Exception.Message -notmatch 'exit 7') { throw }
                $script:failureObserved = $true
            }
        } 6>&1)
        $caught = $script:failureObserved
        $script:failureObserved = $false
        if (-not $caught -or $global:InstallerGitCalls.Count -ne $failAt) {
            throw "installer continued after injected git failure $failAt"
        }
        $falseSuccess = if ($failAt -eq 1) { 'cloned\s+crapper' }
            elseif ($failAt -le 4) { 'pinned\s+crapper' }
            elseif ($failAt -le 14) { 'patched\s+crapper' }
            else { 'patched\s+mutator' }
        if (($messages -join "`n") -match $falseSuccess) { throw "false success after git failure $failAt" }
    }
    Write-Host 'PASS 8 injected git failures stop the installer without false success'
} finally {
    Remove-Item Function:\git, Function:\python -ErrorAction SilentlyContinue
    if (Test-Path $temp) { Remove-Item $temp -Recurse -Force }
    Remove-Variable InstallerGitCalls, InstallerFailAt -Scope Global -ErrorAction SilentlyContinue
}

# Simulated upgrades/retries: execute the installer, but fake every external tool.
# No real clone, venv, pip, network failure or Windows junction is performed.
$recoveryTemp = Join-Path ([IO.Path]::GetTempPath()) ('ub recovery ' + [guid]::NewGuid())
$recoveryRoot = Join-Path $recoveryTemp 'root'
$recoverySkills = Join-Path $recoveryTemp 'skills'
$recoveryPy = Join-Path $recoveryRoot '.venv/Scripts/python.exe'
$desiredPins = @{}
foreach ($match in [regex]::Matches((Get-Content $path -Raw), "(?m)^\s*(crapper|dryer|mutator)\s*=\s*'([0-9a-f]{40})'")) {
    $desiredPins[$match.Groups[1].Value] = $match.Groups[2].Value
}
if ($desiredPins.Count -ne 3) { throw 'expected three installer pins' }
$recoverySkillCount = @(Get-ChildItem (Join-Path $PSScriptRoot '../skills') -Directory).Count
$expectedGate = (Get-FileHash (Join-Path $PSScriptRoot '../bin/ub-gate.py')).Hash

function global:git {
    if ($args[0] -ne '-C') { throw "unexpected clone/native operation: $args" }
    $name = Split-Path $args[1] -Leaf
    switch ($args[2]) {
        'fetch' { if ($global:RecoveryFetchFails) { $global:LASTEXITCODE = 7; return } }
        'checkout' { $global:RecoveryHeads[$name] = $args[-1] }
        'reset' { $global:RecoveryHeads[$name] = $args[-1] }
        'apply' { }
        default { throw "unexpected git operation: $args" }
    }
    $global:LASTEXITCODE = 0
}
function global:python { throw 'unexpected real venv creation in recovery fixture' }
function global:cmd { $global:RecoveryLinks++; $global:LASTEXITCODE = 0 }
function global:InstallerRecoveryPip {
    $global:RecoveryPipCalls++
    if ($global:RecoveryPipCalls -eq $global:RecoveryPipFailAt) {
        Write-Output 'simulated pip/network failure'
        $global:LASTEXITCODE = 7
        return
    }
    if ($args -contains '-e') {
        $name = Split-Path $args[-1] -Leaf
        $global:RecoveryPackages[$name] = $global:RecoveryHeads[$name]
    }
    $global:LASTEXITCODE = 0
}
function Invoke-RecoveryAttempt {
    $global:RecoveryPipCalls = 0
    $global:RecoveryLinks = 0
    $script:recoveryFailed = $false
    $messages = @(& {
        try { & $path -Root $recoveryRoot -Skills $recoverySkills }
        catch {
            if ($_.Exception.Message -notmatch 'exit 7') { throw }
            $script:recoveryFailed = $true
        }
    } 6>&1)
    [pscustomobject]@{ Failed = $script:recoveryFailed; Text = ($messages -join "`n") }
}
try {
    New-Item -ItemType Directory -Force (Split-Path $recoveryPy), $recoverySkills | Out-Null
    Set-Content $recoveryPy 'fake executable, resolved only through the alias below'
    Set-Alias -Scope Global -Name $recoveryPy -Value InstallerRecoveryPip
    Set-Content (Join-Path $recoveryRoot 'keep.txt') 'owned-root sentinel'
    foreach ($name in $desiredPins.Keys) {
        New-Item -ItemType Directory -Force (Join-Path $recoveryRoot "vendor/$name/.git") | Out-Null
    }
    foreach ($failure in @('none', 'fetch', 'pip1', 'pip2', 'pip3', 'pip4')) {
        # Synthetic older revision/package markers; not real historical upstream commits.
        $global:RecoveryHeads = @{}
        $global:RecoveryPackages = @{}
        foreach ($name in $desiredPins.Keys) {
            $global:RecoveryHeads[$name] = ('0' * 40)
            $global:RecoveryPackages[$name] = ('0' * 40)
        }
        Set-Content (Join-Path $recoveryRoot 'ub-gate.py') 'prior installed gate'
        $oldGate = (Get-FileHash (Join-Path $recoveryRoot 'ub-gate.py')).Hash
        $global:RecoveryFetchFails = $failure -eq 'fetch'
        $global:RecoveryPipFailAt = if ($failure -like 'pip*') { [int]$failure.Substring(3) } else { 0 }
        $result = Invoke-RecoveryAttempt
        if ($failure -ne 'none') {
            if (-not $result.Failed -or $result.Text -match '(?m)^(venv|gate|done\.)' -or $global:RecoveryLinks) {
                throw "failure $failure reached publication/success"
            }
            if ((Get-FileHash (Join-Path $recoveryRoot 'ub-gate.py')).Hash -ne $oldGate) {
                throw "failure $failure replaced the old gate"
            }
            if ($failure -eq 'fetch' -and $global:RecoveryPipCalls) { throw 'fetch failure reached pip' }
            if ($failure -like 'pip*' -and $global:RecoveryPipCalls -ne $global:RecoveryPipFailAt) {
                throw "pip continued after $failure"
            }
            if ($failure -in @('pip3', 'pip4') -and $global:RecoveryPackages['crapper'] -ne $desiredPins['crapper']) {
                throw 'fixture did not model a partial editable-package update'
            }
            $global:RecoveryFetchFails = $false
            $global:RecoveryPipFailAt = 0
            $result = Invoke-RecoveryAttempt
        }
        if ($result.Failed -or $result.Text -notmatch '(?m)^done\.' -or $global:RecoveryPipCalls -ne 4 -or
            $global:RecoveryLinks -ne $recoverySkillCount) { throw "retry/update $failure did not complete" }
        foreach ($name in $desiredPins.Keys) {
            if ($global:RecoveryHeads[$name] -ne $desiredPins[$name] -or
                $global:RecoveryPackages[$name] -ne $desiredPins[$name]) { throw "stale pin/package $name" }
        }
        if ((Get-FileHash (Join-Path $recoveryRoot 'ub-gate.py')).Hash -ne $expectedGate) { throw 'gate copy is stale' }
        if ((Get-Content (Join-Path $recoveryRoot 'keep.txt')) -ne 'owned-root sentinel') { throw 'root sentinel changed' }
        Write-Host "PASS simulated pin update/retry after $failure"
    }
} finally {
    Remove-Item -LiteralPath "Alias:$recoveryPy" -ErrorAction SilentlyContinue
    Remove-Item Function:\git, Function:\python, Function:\cmd, Function:\InstallerRecoveryPip -ErrorAction SilentlyContinue
    Remove-Variable RecoveryHeads, RecoveryPackages, RecoveryFetchFails, RecoveryPipFailAt, RecoveryPipCalls, RecoveryLinks -Scope Global -ErrorAction SilentlyContinue
    if (Test-Path $recoveryTemp) { Remove-Item $recoveryTemp -Recurse -Force }
}
