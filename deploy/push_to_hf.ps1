<#
.SYNOPSIS
  Push the VaxAssist Gradio app to the Hugging Face Space pinku4344/vaxassist.

.DESCRIPTION
  1. Clones the Space repo into a new temporary folder OUTSIDE this repository.
  2. Empties the clone (keeps only .git and .gitattributes), so files deleted here
     also disappear from the Space.
  3. Copies in ONLY: app.py, vaxassist/, data/ (without tickets.json),
     deploy/hf_space/README.md and deploy/hf_space/requirements.txt.
     Never copied: .env, .venv, state.sqlite, eval/, tests/, archive/, __pycache__.
  4. Checks that no forbidden file slipped in, then commits and pushes.

  Before the first run: create the Space (Gradio SDK, ZeroGPU hardware), add the
  secret GEMINI_API_KEY and the variables NLU_MODE, LLM_PROVIDER, LLM_MODEL,
  LLM_TEMPERATURE, TODAY in the Space settings, and log in so git can push
  (for example `hf auth login`, or a Hugging Face write token in the Git credential manager).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File deploy\push_to_hf.ps1
#>
param(
    [string]$SpaceUrl = "https://huggingface.co/spaces/pinku4344/vaxassist"
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot          # deploy\ -> repo root
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Work = Join-Path ([System.IO.Path]::GetTempPath()) "vaxassist-space-$Stamp"

function Assert-OutsideRepo([string]$Path) {
    # The clone must never land inside this repository.
    $full = [System.IO.Path]::GetFullPath($Path)
    $root = [System.IO.Path]::GetFullPath($RepoRoot)
    if ($full.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to use $($full): it is inside the repository."
    }
}

function Invoke-Git([string[]]$GitArgs) {
    # Run git and stop the script if it fails.
    & git @GitArgs
    if ($LASTEXITCODE -ne 0) { throw "git $($GitArgs -join ' ') failed (exit $LASTEXITCODE)." }
}

function Copy-Folder([string]$From, [string]$To, [string[]]$SkipFiles) {
    # Copy a folder tree without caches; robocopy exit codes below 8 mean success.
    $roboArgs = @($From, $To, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/XD", "__pycache__", "/XF", "*.pyc") + $SkipFiles
    & robocopy @roboArgs | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy $From failed (exit $LASTEXITCODE)." }
}

Assert-OutsideRepo $Work
Write-Host "Cloning $SpaceUrl into $Work"
Invoke-Git @("clone", $SpaceUrl, $Work)

# 2. Empty the clone except git metadata.
Get-ChildItem -Path $Work -Force |
    Where-Object { $_.Name -ne ".git" -and $_.Name -ne ".gitattributes" } |
    Remove-Item -Recurse -Force

# 3. Copy only what the Space needs.
Copy-Item (Join-Path $RepoRoot "app.py") $Work
Copy-Item (Join-Path $RepoRoot "deploy\hf_space\README.md") $Work
Copy-Item (Join-Path $RepoRoot "deploy\hf_space\requirements.txt") $Work
Copy-Folder (Join-Path $RepoRoot "vaxassist") (Join-Path $Work "vaxassist") @()
Copy-Folder (Join-Path $RepoRoot "data") (Join-Path $Work "data") @("tickets.json")

# 4. Safety check: none of these may be in the Space.
$Forbidden = @(".env", ".venv", "state.sqlite", "eval", "tests", "archive", "tickets.json")
$Found = Get-ChildItem -Path $Work -Recurse -Force |
    Where-Object { $_.FullName -notlike "*\.git\*" -and ($Forbidden -contains $_.Name -or $_.Extension -eq ".sqlite") }
if ($Found) {
    throw "Forbidden files in the Space copy: $(($Found | ForEach-Object FullName) -join ', ')"
}

Push-Location $Work
try {
    Invoke-Git @("add", "-A")
    & git diff --cached --quiet
    if ($LASTEXITCODE -eq 0) {
        Write-Host "No changes to push; the Space is already up to date."
        return
    }
    $Commit = (& git -C $RepoRoot rev-parse --short HEAD).Trim()
    Invoke-Git @("commit", "-m", "Deploy VaxAssist from $Commit")
    Invoke-Git @("push")
    Write-Host "Pushed. The Space rebuilds now: $SpaceUrl"
}
finally {
    Pop-Location
}
Write-Host "Temporary clone kept at $Work (delete it when you no longer need it)."
