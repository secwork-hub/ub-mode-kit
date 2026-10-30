<# Tests the native-command guard without running the installer or downloading tools.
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
