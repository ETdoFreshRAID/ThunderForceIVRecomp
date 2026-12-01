$ErrorActionPreference = 'Stop'
function Apply-PinnedPatch($Repo, $Revision, $Name) {
    $patch = Join-Path $PSScriptRoot "patches/$Name"
    $head = git -C $Repo rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $head -ne $Revision) {
        throw "Initialize the pinned dependency for $Name before preparing the build."
    }
    $argsForCheck = @('-C', ('"' + $Repo + '"'), 'apply', '--reverse', '--check', '--quiet', ('"' + $patch + '"'))
    $probe = Start-Process git -ArgumentList $argsForCheck -NoNewWindow -PassThru -Wait
    if ($probe.ExitCode -eq 0) { return }
    git -C $Repo apply --check $patch
    if ($LASTEXITCODE -ne 0) { throw "Local source conflicts with $Name." }
    git -C $Repo apply $patch
    if ($LASTEXITCODE -ne 0) { throw "Failed to apply $Name." }
}
$engine = Join-Path $PSScriptRoot 'segagenesisrecomp'
Apply-PinnedPatch "$engine/external/m68k-recomp-core" '6326f4f70d9f3b144fa9d39786da61f87c3ed172' 'genesis-control-flow.patch'
Apply-PinnedPatch $engine 'de0309db14a4189b241cb0aa9bfe1c1cf95eb711' 'genesis-engine.patch'
