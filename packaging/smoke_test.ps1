# Installs the freshly built release on a clean Windows machine and tries it out.
# Made for GitHub's build machine: it installs to and uninstalls from the current user.
param([Parameter(Mandatory)][string]$Releases, [Parameter(Mandatory)][string]$Version, [string]$Shots = "shots")
$ErrorActionPreference = "Stop"
if (-not $env:CI) { throw "This installs and uninstalls the app, so it only runs on a build machine." }
New-Item -ItemType Directory -Force $Shots | Out-Null
$Shots = (Resolve-Path $Shots).Path
$app = "$env:LOCALAPPDATA\BB2SoulLink"
$data = "$env:LOCALAPPDATA\BB2 Soul Link Data"
$env:BB2SL_SANDBOX = $env:LOCALAPPDATA      # test mode: turns on the test views

function Check($ok, $what) { if ($ok) { "ok    $what" } else { throw "FAILED: $what" } }
function View($exe, $view) {
    $env:BB2SL_SHOT = "$Shots\$view.png"; $env:BB2SL_SHOT_VIEW = $view
    $p = Start-Process $exe -PassThru
    if (-not $p.WaitForExit(120000)) { $p.Kill(); throw "The '$view' view hung" }
    Check (Test-Path $env:BB2SL_SHOT) "the '$view' view opens"
    Remove-Item Env:BB2SL_SHOT, Env:BB2SL_SHOT_VIEW
}
function Screen($name) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save("$Shots\screen-$name.png")
}

# ----- the installer -----
Start-Process "$Releases\BB2SoulLink-win-Setup.exe" -ArgumentList "--silent" -Wait
$exe = "$app\current\BB2 Soul Link.exe"
Check (Test-Path $exe) "the installer puts the program in place"
Check ((Get-Item $exe).VersionInfo.ProductVersion -eq $Version) "it is version $Version"
$lnk = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\BB2 Soul Link.lnk"
Check (Test-Path $lnk) "it makes a Start menu shortcut"
Get-Process "BB2 Soul Link" -ErrorAction SilentlyContinue | Stop-Process -Force
View $exe "main"
View $exe "firstrun"        # downloads melonDS and the randomizer for real
Check (Test-Path "$data\config.json") "settings are kept outside the program folder"
Check (Test-Path "$data\randomizer\BB2-Randomizer.exe") "setup gets the randomizer"
$melon = "$data\melonDS\melonDS.exe"
Check (Test-Path $melon) "setup gets melonDS"

# melonDS has to accept the short settings file the launcher makes for it
$p = Start-Process $melon -PassThru
$null = $p.Handle                           # so its exit code can be read later
for ($i = 0; $i -lt 60 -and -not $p.HasExited -and -not $p.MainWindowTitle; $i++) { Start-Sleep 1; $p.Refresh() }
Start-Sleep 3
Check (-not $p.HasExited -and $p.MainWindowTitle -like "melonDS*") "melonDS starts"
Screen "melonDS"
taskkill /PID $p.Id                         # the way the launcher closes it
if (-not $p.WaitForExit(15000)) { Screen "melonDS-stuck"; $p.Kill(); throw "melonDS didn't close" }
Check ($p.ExitCode -eq 0) "melonDS closes without crashing"
$toml = Get-Content "$data\melonDS\melonDS.toml" -Raw
Check ($toml -match "(?m)^A = 88" -and $toml -match "(?m)^HK_FastForward = 32") "melonDS keeps the default keys"
Check ($toml.Length -gt 1500) "melonDS filled in the rest of its settings"
View $exe "settings"
View $exe "panel"

# ----- uninstalling keeps the runs -----
Start-Process "$app\Update.exe" -ArgumentList "uninstall", "--silent" -Wait
Start-Sleep 3
Check (-not (Test-Path $exe)) "uninstalling removes the program"
Check (Test-Path "$data\config.json") "uninstalling keeps your runs and settings"

# ----- the portable zip -----
$port = "$env:LOCALAPPDATA\portable test"
Expand-Archive "$Releases\BB2SoulLink-win-Portable.zip" $port
View "$port\current\BB2 Soul Link.exe" "setup"
Check (Test-Path "$port\data\config.json") "the portable version keeps its data beside it"
"`nAll checks passed."
