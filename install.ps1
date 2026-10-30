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
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$vendor = Join-Path $Root 'vendor'
$repos = @('crapper', 'dryer', 'mutator')

New-Item -ItemType Directory -Force $vendor, $Skills | Out-Null

foreach ($repo in $repos) {
    $dir = Join-Path $vendor $repo
    if (Test-Path (Join-Path $dir '.git')) {
        git -C $dir fetch --quiet origin
        git -C $dir reset --hard --quiet origin/HEAD
        Write-Host "updated  $repo"
    }
    else {
        git clone --quiet --depth 1 "https://github.com/unclebob/$repo.git" $dir
        Write-Host "cloned   $repo"
    }
}

foreach ($patch in Get-ChildItem (Join-Path $here 'patches') -Filter *.patch | Sort-Object Name) {
    $repo = if ($patch.Name -match 'crapper') { 'crapper' } elseif ($patch.Name -match 'mutator') { 'mutator' } else { $null }
    if (-not $repo) { Write-Warning "no target for $($patch.Name)"; continue }
    $dir = Join-Path $vendor $repo
    git -C $dir apply --check $patch.FullName 2>$null
    if ($LASTEXITCODE -eq 0) {
        git -C $dir apply $patch.FullName
        Write-Host "patched  $repo <- $($patch.Name)"
    }
    else {
        git -C $dir apply --reverse --check $patch.FullName 2>$null
        if ($LASTEXITCODE -eq 0) { Write-Host "applied  $repo (already patched)" }
        else { throw "patch $($patch.Name) does not fit $repo - upstream changed, fix the patch first" }
    }
}

$venv = Join-Path $Root '.venv'
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    python -m venv $venv
}
$py = Join-Path $venv 'Scripts\python.exe'
& $py -m pip install --quiet --upgrade pip
foreach ($repo in $repos) {
    & $py -m pip install --quiet -e (Join-Path $vendor $repo)
    if ($LASTEXITCODE -ne 0) { throw "pip install failed for $repo" }
}
Write-Host "venv     $venv"

foreach ($skill in Get-ChildItem (Join-Path $here 'skills') -Directory) {
    $link = Join-Path $Skills $skill.Name
    if (Test-Path $link) {
        $item = Get-Item $link -Force
        if ($item.LinkType -eq 'Junction') { (Get-Item $link).Delete(); Write-Host "relinked $($skill.Name)" }
        else { Write-Warning "$link exists and is not a junction - left alone"; continue }
    }
    cmd /c mklink /J "$link" "$($skill.FullName)" | Out-Null
    Write-Host "linked   $($skill.Name)"
}

Write-Host ''
Write-Host "done. gate: & '$py' '$here\bin\ub-gate.py' <path>"
