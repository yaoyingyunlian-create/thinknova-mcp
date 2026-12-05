param([string]$Destination = (Join-Path (Get-Location) 'thinknova-toolkit'), [ValidateSet('GitHub', 'Gitee')][string]$Source = 'GitHub', [switch]$PrepareFFmpeg, [switch]$PrepareGit)
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = $OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$runtime = Join-Path $env:LOCALAPPDATA 'ThinkNova\runtime'
function Install-PortableDependency([bool]$IsGit) {
    $package = if ($IsGit) { 'Git.MinGit' } else { 'Gyan.FFmpeg' }
    $directory = if ($IsGit) { 'mingit' } else { 'ffmpeg-bin' }
    $target = Join-Path $runtime $directory
    if ($IsGit -and (Test-Path -LiteralPath "$target\cmd\git.exe")) { return }
    if (-not $IsGit -and (Test-Path "$target\ffmpeg.exe") -and (Test-Path "$target\ffprobe.exe")) { return }
    if (Test-Path -LiteralPath $target) { throw "PORTABLE_RUNTIME_CONFLICT: $target" }
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "DEPENDENCY_DOWNLOAD_UNAVAILABLE: winget missing for $package" }
    $stage = Join-Path $runtime ('download-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    & winget download --exact --source winget --id $package --download-directory $stage --accept-source-agreements --accept-package-agreements --disable-interactivity
    if ($LASTEXITCODE -ne 0) { throw "DEPENDENCY_DOWNLOAD_FAILED: $package exit $LASTEXITCODE" }
    $archive = Get-ChildItem -LiteralPath $stage -Filter '*.zip' | Select-Object -First 1
    if (-not $archive) { throw "DEPENDENCY_ARCHIVE_UNAVAILABLE: $package" }
    $unpacked = Join-Path $stage 'unpacked'
    Expand-Archive -LiteralPath $archive.FullName -DestinationPath $unpacked
    if ($IsGit) {
        if (-not (Test-Path -LiteralPath "$unpacked\cmd\git.exe")) { throw 'GIT_ARCHIVE_INCOMPLETE' }
        $bin = $unpacked
    } else {
        $exe = Get-ChildItem -LiteralPath $unpacked -Recurse -Filter ffmpeg.exe | Select-Object -First 1
        if (-not $exe -or -not (Test-Path (Join-Path $exe.DirectoryName 'ffprobe.exe'))) { throw 'FFMPEG_ARCHIVE_INCOMPLETE' }
        $bin = $exe.DirectoryName
    }
    if (-not ([IO.Path]::GetFullPath($bin)).StartsWith(([IO.Path]::GetFullPath($stage) + '\'), [StringComparison]::OrdinalIgnoreCase)) { throw 'DEPENDENCY_ARCHIVE_PATH_INVALID' }
    [IO.Directory]::Move($bin, $target)
    Remove-Item -LiteralPath $archive.FullName
}
if ($PrepareFFmpeg -or $PrepareGit) { Install-PortableDependency ([bool]$PrepareGit); exit 0 }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Install-PortableDependency $true
    $env:Path = "$runtime\mingit\cmd;" + $env:Path
}
$python = $null
$portablePython = Join-Path $runtime 'python-3.12.10\tools\python.exe'
$candidates = @($portablePython)
if (Get-Command py -ErrorAction SilentlyContinue) {
    try { $candidates += (& py -3 -c 'import sys; print(sys.executable)' 2>$null) } catch { Write-Verbose 'Python launcher unavailable' }
}
if (Get-Command python -ErrorAction SilentlyContinue) { $candidates += (Get-Command python).Source }
foreach ($candidate in $candidates) {
    if (-not $candidate -or -not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
    try { & $candidate -c 'import sys, ssl, venv; sys.exit(0 if sys.version_info >= (3,10) else 1)' } catch { continue }
    if ($LASTEXITCODE -eq 0) { $python = $candidate; break }
}
if (-not $python) {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'PYTHON_X64_REQUIRED: supply a compatible Python 3.10+ interpreter.' }
    $stage = Join-Path $runtime ('python-download-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    $zip = Join-Path $stage 'python.zip'
    Invoke-WebRequest -UseBasicParsing 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -OutFile $zip
    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne '0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8') { throw 'PYTHON_ARCHIVE_INTEGRITY_FAILED' }
    Expand-Archive -LiteralPath $zip -DestinationPath "$stage\unpacked"
    [IO.Directory]::Move("$stage\unpacked", (Join-Path $runtime 'python-3.12.10'))
    Remove-Item -LiteralPath $zip
    $python = $portablePython
    & $python -c 'import ssl, venv, ensurepip'
    if ($LASTEXITCODE -ne 0) { throw 'PYTHON_REPAIR_NOT_EFFECTIVE' }
}
$github = 'https://github.com/yaoyingyunlian-create/thinknova-mcp.git'
$gitee = 'https://gitee.com/zhongjianghua_admin/thinknova-mcp.git'
$repository = if ($Source -eq 'Gitee') { $gitee } else { $github }
$workspace = (Get-Location).Path
if (-not (Test-Path -LiteralPath $Destination)) {
    # Probe before cloning so a Schannel failure never leaves a partial destination.
    $transport = @()
    $savedPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $probe = & git ls-remote --exit-code $repository refs/heads/main 2>&1
        if ($LASTEXITCODE -ne 0 -and ($probe -join ' ') -match 'SEC_E_NO_CREDENTIALS|schannel') {
            $transport = @('-c', 'http.sslBackend=openssl', '-c', 'http.sslVerify=true')
        }
    } finally { $ErrorActionPreference = $savedPreference }
    & git @transport -c core.autocrlf=false clone --branch main $repository $Destination
    if ($LASTEXITCODE -ne 0) { throw 'TOOLKIT_CLONE_FAILED: verify the selected Git source and its main branch.' }
} else {
    $remote = & git -C $Destination remote get-url origin
    if ($LASTEXITCODE -ne 0 -or $remote -notin @($github, $gitee, 'git@github.com:yaoyingyunlian-create/thinknova-mcp.git')) { throw 'DESTINATION_CONFLICT: existing directory is not the expected toolkit; preserved without changes.' }
}
& $python (Join-Path $Destination 'bootstrap.py') update --workspace $workspace --json
if ($LASTEXITCODE -ne 0) { throw "TOOLKIT_SETUP_FAILED: exit $LASTEXITCODE. See the specific dependency error above." }
