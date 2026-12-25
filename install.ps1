# Installs Aria on Windows with Docker Desktop. Needs nothing else: no Python, no WSL shell.
#
#   .\install.ps1                          asks on a page in your browser, then builds and starts
#   .\install.ps1 -Terminal                asks here instead
#   .\install.ps1 -Setup strata -Yes       asks nothing
#   .\install.ps1 -Setup own-server -Server http://192.168.1.50:1234/v1 -ServerModel NAME -Yes
#   .\install.ps1 -Check                   says what fits this computer, changes nothing
# Keys are read from the environment: OPEN_ROUTER_KEY, OWN_MODEL_API_KEY.
#
# Run it again at any time to choose other models or extras: secrets and data are kept.
# If Windows refuses to run it: powershell -ExecutionPolicy Bypass -File install.ps1
[CmdletBinding()]
param(
    [string]$Setup,
    [string]$Server,
    [string]$ServerModel,
    [string]$ServerContext,
    [string]$Modules,
    [ValidateSet('on', 'off')][string]$Pictures,
    [string]$Name,
    [string]$TimeZone,
    [ValidateSet('on', 'off')][string]$Jobs,
    [switch]$Terminal,
    [switch]$Yes,
    [switch]$Check,
    [switch]$NoStart
)

$Root = $PSScriptRoot
$Compose = Join-Path $Root 'stacks\brain\docker-compose.yml'
$EnvFile = Join-Path $Root 'stacks\brain\.env'
$Python = 'python:3.14-slim'
$SetupPage = 'aria-setup'
# PowerShell 7 quotes for native programs by itself, 5.1 does not: this makes both do what 5.1 does.
$PSNativeCommandArgumentPassing = 'Legacy'

function Say($Text) { Write-Host $Text -ForegroundColor Cyan }
function Stop-Install($Text) { Write-Host $Text -ForegroundColor Red; exit 1 }

function Read-Setting([string]$Name) {
    if (-not (Test-Path $EnvFile)) { return '' }
    $line = Get-Content $EnvFile | Where-Object { $_ -match "^$Name=" } | Select-Object -Last 1
    if ($line) { $line.Substring($Name.Length + 1).Trim() } else { '' }
}
function Split-Profiles([string]$Text) { @($Text -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }

# Windows PowerShell turns what a program writes to stderr into errors: only the exit code counts here.
function Invoke-Quiet([scriptblock]$Command) {
    $before = $ErrorActionPreference
    $ErrorActionPreference = 'SilentlyContinue'
    try { & $Command 2>$null } finally { $script:Failed = $LASTEXITCODE -ne 0; $ErrorActionPreference = $before }
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Stop-Install 'Docker is not installed. Get Docker Desktop: https://docs.docker.com/desktop/setup/install/windows-install/'
}
$memory = Invoke-Quiet { docker info --format '{{.MemTotal}}' }
if ($Failed -or -not $memory) { Stop-Install 'Docker is installed but not running. Start Docker Desktop, wait until it is ready, and try again.' }
Invoke-Quiet { docker compose version } | Out-Null
if ($Failed) { Stop-Install 'Docker Compose version 2 is missing. Update Docker Desktop.' }

Say 'Looking at this computer...'
Invoke-Quiet { docker image inspect $Python } | Out-Null
if ($Failed) { docker pull --quiet $Python; if ($LASTEXITCODE -ne 0) { Stop-Install 'The Python image could not be downloaded. Is the internet reachable?' } }

$facts = @{
    os            = 'windows'
    arch          = $env:PROCESSOR_ARCHITECTURE
    docker_ram_gb = [math]::Round([double]$memory / 1GB)
    disk_gb       = [math]::Floor((Get-Item $env:LOCALAPPDATA).PSDrive.Free / 1GB)
    busy_ports    = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty LocalPort -Unique)
}
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $card = Invoke-Quiet { nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits } | Select-Object -First 1
    if ($card) {
        $part = $card -split ',\s*'
        # The card counts only when a container sees it.
        Invoke-Quiet { docker run --rm --gpus all $Python true } | Out-Null
        if (-not $Failed) {
            $facts.gpu = @{ name = $part[0]; vram_gb = [math]::Round([int]$part[1] / 1024); driver = [int]($part[2] -split '\.')[0] }
        }
    }
}
Invoke-Quiet { docker volume inspect brain_aria_pg_data } | Out-Null
$facts.old_database = -not $Failed
$iana = $null
try { if ([TimeZoneInfo]::TryConvertWindowsIdToIanaId([TimeZoneInfo]::Local.Id, [ref]$iana)) { $facts.timezone = $iana } } catch { }

$found = if ($facts.gpu) { "$($facts.gpu.name), $($facts.gpu.vram_gb) GB" } else { 'no NVIDIA card for Docker' }
Write-Host "  Docker: $($facts.docker_ram_gb) GB of memory. Disk: $($facts.disk_gb) GB free. Card: $found"

# Made here and not in a container: a folder made by root there is one Aria cannot write to.
foreach ($folder in 'aria_memories', 'instance\souvenirs', 'stacks\brain\secrets') {
    New-Item -ItemType Directory -Force -Path (Join-Path $Root $folder) | Out-Null
}

# The facts go through a file: quotes do not survive the way into a native program in Windows PowerShell.
$instance = Join-Path $Root 'instance'
New-Item -ItemType Directory -Force -Path $instance | Out-Null
$factsFile = Join-Path $instance 'install-facts.json'
[IO.File]::WriteAllText($factsFile, ($facts | ConvertTo-Json -Compress -Depth 4))

$profilesBefore = Split-Profiles (Read-Setting 'COMPOSE_PROFILES')
$answered = $Yes -or $Check -or $Terminal -or $Setup -or $Name -or $TimeZone -or $Jobs -or $Pictures -or $PSBoundParameters.ContainsKey('Modules')
$question = @()
if ($Setup) { $question += '--setup', $Setup }
if ($Server) { $question += '--server', $Server }
if ($ServerModel) { $question += '--server-model', $ServerModel }
if ($ServerContext) { $question += '--server-context', $ServerContext }
if ($PSBoundParameters.ContainsKey('Modules')) { $question += "--modules=$Modules" }
if ($Pictures) { $question += '--pictures', $Pictures }
if ($Name) { $question += '--name', $Name }
if ($TimeZone) { $question += '--timezone', $TimeZone }
if ($Jobs) { $question += '--jobs', $Jobs }
if ($Yes -or $Check) { $question += '--yes' }
if ($Check) { $question += '--dry-run' }
$interactive = if ($Yes -or $Check) { @() } else { @('-it') }
$script = 'pip install -q --root-user-action=ignore --disable-pip-version-check "pyyaml>=6,<7" && exec python scripts/aria_install.py --facts "$(cat instance/install-facts.json)" "$@"'
$script = $script.Replace('"', '\"')
if ($answered) {
    docker run --rm @interactive -v "${Root}:/aria" -w /aria -e OPEN_ROUTER_KEY -e OWN_MODEL_API_KEY $Python sh -c $script install @question
    $code = $LASTEXITCODE
}
else {
    # The page: published on this computer only, and it answers nobody without the token in its address.
    $port = 8099
    while ($facts.busy_ports -contains $port) { $port++ }
    $env:SETUP_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    $code = 1
    try {
        Invoke-Quiet { docker rm -f $SetupPage } | Out-Null
        docker run -d --name $SetupPage -p "127.0.0.1:${port}:8099" -v "${Root}:/aria" -w /aria -e SETUP_TOKEN $Python sh -c $script install --page 8099 | Out-Null
        if ($LASTEXITCODE -ne 0) { Stop-Install 'The page could not be started. Ask in the terminal instead: .\install.ps1 -Terminal' }
        $up = $false
        foreach ($try in 1..60) {
            try { $null = Invoke-WebRequest "http://127.0.0.1:$port/" -UseBasicParsing -TimeoutSec 3; $up = $true; break } catch { Start-Sleep 1 }
            if ((Invoke-Quiet { docker inspect -f '{{.State.Running}}' $SetupPage }) -ne 'true') { break }
        }
        if ($up) {
            $address = "http://127.0.0.1:$port/#$env:SETUP_TOKEN"
            Say "`nChoose on the page in your browser. If it did not open:"
            Write-Host "  $address"
            try { Start-Process $address } catch { }
            Write-Host 'Waiting for your choice (Ctrl+C stops the installer)...'
        }
        $code = [int](docker wait $SetupPage)
        docker logs $SetupPage
    }
    finally {
        Invoke-Quiet { docker rm -f $SetupPage } | Out-Null
        Remove-Item Env:\SETUP_TOKEN -ErrorAction SilentlyContinue
    }
}
Remove-Item $factsFile -ErrorAction SilentlyContinue
if ($code -ne 0) { exit $code }
if ($Check -or $NoStart) { exit 0 }

# Folders an earlier start made as root are given to the user the containers run as.
docker run --rm -v "${Root}:/aria" $Python chown -R 1001 /aria/aria_memories /aria/stacks/brain/secrets

Say "`nBuilding. The first time this downloads several gigabytes."
docker compose -f $Compose build
if ($LASTEXITCODE -ne 0) { Stop-Install 'The build failed. The lines above say why.' }
Say "`nStarting."
docker compose -f $Compose up -d
if ($LASTEXITCODE -ne 0) { Stop-Install 'Not every container started. The lines above say which; docker logs <name> says why.' }

# Containers of a choice that was dropped would keep running, and a model server would keep the card. Their data stays.
$profilesNow = Split-Profiles (Read-Setting 'COMPOSE_PROFILES')
$wanted = @(docker compose -f $Compose config --services)
foreach ($dropped in $profilesBefore | Where-Object { $profilesNow -notcontains $_ }) {
    $env:COMPOSE_PROFILES = $dropped
    $left = @(docker compose -f $Compose config --services | Where-Object { $wanted -notcontains $_ })
    if ($left) { Say "No longer chosen: $($left -join ', ')"; docker compose -f $Compose rm --stop --force @left }
    Remove-Item Env:\COMPOSE_PROFILES
}

$web = "http://localhost:$(Read-Setting 'ARIA_WEB_PORT')"
$api = "http://localhost:$(Read-Setting 'ARIA_API_PORT')"
Write-Host 'Waiting for the dashboard and the API' -NoNewline
$ready = $false
foreach ($try in 1..60) {
    try {
        $null = Invoke-WebRequest "$web/" -UseBasicParsing -TimeoutSec 5
        $null = Invoke-WebRequest "$api/health" -UseBasicParsing -TimeoutSec 5
        $ready = $true
        break
    } catch { Write-Host '.' -NoNewline; Start-Sleep 5 }
}
Write-Host ''
docker run --rm -v "${Root}:/aria" -w /aria $Python python scripts/aria_doctor.py check --report instance/doctor_report.json | Select-Object -Last 2

if (-not $ready) { Stop-Install "She does not answer yet. Look at: docker compose -f $Compose ps" }
Say "`nAria is there: $web/chat/"
if ($profilesNow -contains 'strata') {
    Write-Host 'Her local model loads now, about a minute. The very first time it is downloaded before that: 28 GB. Until then only a cloud model can answer.'
    Write-Host '  Follow it:  docker logs -f aria-strata'
}
if ($profilesNow -contains 'images') {
    Write-Host 'The model that draws is downloaded once, 5.2 GB. Follow it:  docker logs -f aria-images-models'
}
Write-Host "  Models: $web/models#manage   Extras: $web/modules   Her schedule: $web/operations/cron/"
Write-Host "  Stop:   docker compose -f stacks/brain/docker-compose.yml down   (her data stays)"
