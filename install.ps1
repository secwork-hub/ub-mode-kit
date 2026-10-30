<#
.SYNOPSIS
    Install ub-mode-kit: vendor crapper/dryer/mutator, apply the Windows patches, create the
    venv, and link the skills into the agent skills directory.

.DESCRIPTION
    Idempotent: re-running updates the vendor clones and reapplies nothing that is already
    applied. Any step that cannot be done exactly (a patch that no longer fits, pip failure)
    stops the script instead of reporting success.

.EXAMPLE
    pwsh -File .\install.ps1
    pwsh -File .\install.ps1 -Root D:\Tools\ub-mode-kit -Skills C:\Users\me\.dsh\skills
#>
param(
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'ub-mode-kit'),
    [string]$Skills = (Join-Path $env:USERPROFILE '.dsh\skills')
)

$ErrorActionPreference = 'Stop'

# PowerShell's ErrorActionPreference does not reliably stop on native exit codes.
# Keep the check shared so every git/python/cmd call has the same failure boundary.
function Invoke-CheckedNative {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Command failed (exit $LASTEXITCODE): $($Arguments -join ' ')"
    }
}
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$vendor = Join-Path $Root 'vendor'
$repos = @('crapper', 'dryer', 'mutator')

New-Item -ItemType Directory -Force $vendor, $Skills | Out-Null

# Pinned upstream commits. A gate that silently follows upstream cannot be reproduced and
# cannot be trusted: bump a pin on purpose, run tests/e2e.py, then commit the new table.
$pins = [ordered]@{
    crapper = '6fd92c4c9bcc56efb64a2f8743d5a2993bcfd42d'
    dryer   = '66ff6d21a42c04afcad89c78a80066176d1294b0'
    mutator = 'a5a0cb803b66e0cdb8bf471b3b08af701d424a41'
}

foreach ($repo in $repos) {
    $dir = Join-Path $vendor $repo
    if (-not (Test-Path (Join-Path $dir '.git'))) {
        Invoke-CheckedNative git @('clone', '--quiet', "https://github.com/unclebob/$repo.git", $dir)
        Write-Host "cloned   $repo"
    }
    Invoke-CheckedNative git @('-C', $dir, 'fetch', '--quiet', 'origin')
    Invoke-CheckedNative git @('-C', $dir, 'checkout', '--quiet', '--force', $pins[$repo])
    Invoke-CheckedNative git @('-C', $dir, 'reset', '--hard', '--quiet', $pins[$repo])
    Write-Host "pinned   $repo @ $($pins[$repo].Substring(0, 7))"
}

foreach ($patch in Get-ChildItem (Join-Path $here 'patches') -Filter *.patch | Sort-Object Name) {
    $repo = if ($patch.Name -match 'crapper') { 'crapper' } elseif ($patch.Name -match 'mutator') { 'mutator' } else { $null }
    if (-not $repo) { Write-Warning "no target for $($patch.Name)"; continue }
    $dir = Join-Path $vendor $repo
    # Each clone was reset to its pin above; keep git's diagnostics if the patch fails.
    Invoke-CheckedNative git @('-C', $dir, 'apply', '--check', $patch.FullName)
    Invoke-CheckedNative git @('-C', $dir, 'apply', $patch.FullName)
    Write-Host "patched  $repo <- $($patch.Name)"
}

$venv = Join-Path $Root '.venv'
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    Invoke-CheckedNative python @('-m', 'venv', $venv)
}
$py = Join-Path $venv 'Scripts\python.exe'
Invoke-CheckedNative $py @('-m', 'pip', 'install', '--quiet', '--upgrade', 'pip')
foreach ($repo in $repos) {
    Invoke-CheckedNative $py @('-m', 'pip', 'install', '--quiet', '-e', (Join-Path $vendor $repo))
}
Write-Host "venv     $venv"

# The skills call <Root>\ub-gate.py, so a stale copy there would keep an old verdict alive.
Copy-Item (Join-Path $here 'bin\ub-gate.py') (Join-Path $Root 'ub-gate.py') -Force
Write-Host "gate     $(Join-Path $Root 'ub-gate.py')"

foreach ($skill in Get-ChildItem (Join-Path $here 'skills') -Directory) {
    $link = Join-Path $Skills $skill.Name
    $wasLink = $false
    if (Test-Path $link) {
        $item = Get-Item $link -Force
        if ($item.LinkType -eq 'Junction') { (Get-Item $link).Delete(); $wasLink = $true }
        else { Write-Warning "$link exists and is not a junction - left alone"; continue }
    }
    Invoke-CheckedNative cmd @('/c', 'mklink', '/J', $link, $skill.FullName) | Out-Null
    if ($wasLink) { Write-Host "relinked $($skill.Name)" } else { Write-Host "linked   $($skill.Name)" }
}

Write-Host ''
Write-Host "done. gate: & '$py' '$here\bin\ub-gate.py' <path>"
