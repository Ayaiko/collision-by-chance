[CmdletBinding()]
param(
    [switch]$VerifySerial,
    [string]$Port,
    [string]$LabPath = 'C:\CEDT3_1\IoT\lab4',
    [string]$ConfigFile
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$local = Join-Path $root '.local'
New-Item -ItemType Directory -Path $local -Force | Out-Null
$report = Join-Path $local ('windows-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.txt')
$packageUrl = 'https://espressif.github.io/arduino-esp32/package_esp32_index.json'
function Log([string]$Message) {
    Write-Host $Message
    Add-Content -LiteralPath $report -Value $Message
}
function IdleForInstall {
    if (Get-Process -Name 'Arduino IDE','arduino' -ErrorAction SilentlyContinue) {
        throw 'Package changes are needed. Close the Arduino IDE after its update finishes and rerun.'
    }
}
function Cli([string[]]$Arguments) {
    $parameters = $script:globalFlags + $Arguments
    $output = & $script:cli @parameters
    if ($LASTEXITCODE -ne 0) { throw "Arduino CLI failed: $($Arguments[0]) $($Arguments[1]) (exit $LASTEXITCODE)" }
    $output
}
function Ports {
    foreach ($dev in @(Get-PnpDevice -PresentOnly -Class Ports -ErrorAction SilentlyContinue)) {
        if ($dev.FriendlyName -match '\((COM\d+)\)') {
            $name = $Matches[1]
            $cid = Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName 'DEVPKEY_Device_ContainerId' -ErrorAction SilentlyContinue
            [pscustomobject]@{ Port=$name; Id=$dev.InstanceId; Name=$dev.FriendlyName; Container=[string]$cid.Data }
        }
    }
}
try {
    $os = Get-CimInstance Win32_OperatingSystem
    Log ("Host: {0} {1} (build {2})" -f $os.Caption,$os.OSArchitecture,$os.BuildNumber)
    Log ("SerialPort names: " + ([System.IO.Ports.SerialPort]::GetPortNames() -join ', '))
    Log ('USB devices: ' + ((Get-PnpDevice -PresentOnly | Where-Object InstanceId -Like 'USB\VID_*' |
            Select-Object -Property @('FriendlyName','InstanceId') | Format-Table -AutoSize | Out-String).Trim()))
    Log ('Serial interfaces: ' + ((Ports | Format-Table -AutoSize | Out-String).Trim()))
    if (Test-Path -LiteralPath $LabPath) {
        $definitions = @(foreach ($f in Get-ChildItem -LiteralPath $LabPath -Filter '*.ino' -File) {
            foreach ($match in Select-String -LiteralPath $f.FullName -Pattern '^\s*void\s+(setup|loop)\s*\(\s*(?:void\s*)?\)\s*(?:\{|$)') {
                [pscustomobject]@{Name=$match.Matches[0].Groups[1].Value; File=$f.Name; Line=$match.LineNumber}
            }
        })
        Log ('Old lab sketch definitions (read only): ' + (($definitions | Format-Table | Out-String).Trim()))
        foreach ($group in @($definitions | Group-Object Name | Where-Object Count -gt 1)) {
            Log ("Old lab still has duplicate {0} in {1}" -f $group.Name,($group.Group.File -join ', '))
        }
    } else { Log "Old lab not found at $LabPath" }

    $ideDirs = @("$env:ProgramFiles\Arduino IDE","$env:LOCALAPPDATA\Programs\Arduino IDE",
                 "${env:ProgramFiles(x86)}\Arduino IDE")
    $uninstall = @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
                   'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
                   'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*')
    $ideDirs += @(Get-ItemProperty -Path $uninstall -ErrorAction SilentlyContinue |
                 Where-Object { $_.DisplayName -like 'Arduino IDE*' -and $_.InstallLocation } |
                 ForEach-Object { $_.InstallLocation })
    $ideDirs += @(Get-Process -Name 'Arduino IDE' -ErrorAction SilentlyContinue |
                 Where-Object Path | ForEach-Object { Split-Path $_.Path })
    foreach ($dir in ($ideDirs | Select-Object -Unique)) {
        if (Test-Path "$dir\Arduino IDE.exe") { Log "Arduino IDE: $dir" }
    }
    $found = Get-Command arduino-cli.exe -ErrorAction SilentlyContinue
    $script:cli = if ($found) { $found.Source } else { $null }
    foreach ($dir in $ideDirs) {
        $bundled = Join-Path $dir 'resources\app\lib\backend\resources\arduino-cli.exe'
        if (Test-Path $bundled) {
            Log "IDE bundled CLI: $bundled"
            if (-not $script:cli) { $script:cli = $bundled }
        }
    }
    if (-not $script:cli) {
        $script:cli = Join-Path $local 'tools\arduino-cli.exe'
        if (-not (Test-Path $script:cli)) {
            IdleForInstall
            $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'ARM64' } else { '64bit' }
            $release = Invoke-RestMethod 'https://api.github.com/repos/arduino/arduino-cli/releases/tags/v1.6.0'
            $zipName = "arduino-cli_1.6.0_Windows_$arch.zip"
            $asset = $release.assets | Where-Object name -eq $zipName
            if (-not $asset -or $asset.digest -notmatch '^sha256:') { throw "No verified official CLI asset: $zipName" }
            $zip = Join-Path $local $zipName
            Invoke-WebRequest -UseBasicParsing $asset.browser_download_url -OutFile $zip
            if (('sha256:'+(Get-FileHash $zip -Algorithm SHA256).Hash) -ne $asset.digest) { throw 'CLI checksum mismatch' }
            Expand-Archive -LiteralPath $zip -DestinationPath (Split-Path $script:cli) -Force
        }
    }
    $script:globalFlags = @('--no-color','--additional-urls',$packageUrl)
    if (-not $ConfigFile -and (Test-Path "$env:USERPROFILE\.arduinoIDE\arduino-cli.yaml")) {
        $ConfigFile = "$env:USERPROFILE\.arduinoIDE\arduino-cli.yaml"
    }
    if ($ConfigFile) { $script:globalFlags += @('--config-file',$ConfigFile) }
    Log ("CLI: $script:cli " + (Cli @('version')))
    $cores = Cli @('core','list')
    if (-not ($cores -match '^esp32:esp32\s')) {
        IdleForInstall
        Cli @('core','update-index') | Out-Host
        Cli @('core','install','esp32:esp32') | Out-Host
    }
    $need = @('Adafruit_VL53L0X','Adafruit MPU6050','Adafruit BMP280 Library',
              'Adafruit Unified Sensor','Adafruit BusIO','ArduinoJson','PubSubClient','IRremote')
    foreach ($name in $need) {
        $libs = ((Cli @('lib','list','--json') | Out-String) | ConvertFrom-Json).installed_libraries
        $present = $libs | Where-Object { $_.library.name -eq $name } | Select-Object -First 1
        $minMajor = if ($name -eq 'ArduinoJson') { 7 } elseif ($name -eq 'IRremote') { 4 } else { 0 }
        $upgradeNeeded = $present -and $minMajor -gt 0 -and [int]($present.library.version -split '\.')[0] -lt $minMajor
        if (-not $present -or $upgradeNeeded) {
            IdleForInstall
            Cli @('lib','install',$name) | Out-Host
        }
    }
    Log ("Installed cores: " + ((Cli @('core','list')) -join [Environment]::NewLine))
    Log ("Installed libraries: " + ((Cli @('lib','list')) -join [Environment]::NewLine))
    Log ("Board list: " + ((Cli @('board','list')) -join [Environment]::NewLine))
    $fqbn = 'esp32:esp32:esp32c3:CDCOnBoot=cdc,UploadSpeed=115200'
    $props = Cli @('board','details','-b',$fqbn,'--show-properties')
    if (-not ($props -match '^build\.cdc_on_boot=1\s*$') -or -not ($props -match '^upload\.speed=115200\s*$')) {
        throw "Board definition does not confirm CDC on boot and 115200: $fqbn"
    }
    Log "Verified build options: $fqbn"
    $tested = @()
    foreach ($d in Get-ChildItem (Join-Path $root 'tests') -Directory | Sort-Object Name) {
        $build = Join-Path $local ('build\'+$d.Name)
        try {
            Cli @('compile','-b',$fqbn,'--library',(Join-Path $root 'libraries\RoverConfig'),
                  '--build-path',$build,$d.FullName) | Out-Host
            Log ("Compile PASS " + $d.Name)
        } catch { Log ("Compile FAIL " + $d.Name + ' ' + $_.Exception.Message); $tested += $d.Name }
    }
    if ($tested.Count) { throw "Unsuccessful builds: $($tested -join ', ')" }
    if (-not $VerifySerial) { Log 'Upload and serial capture not requested in this invocation.'; return }

    $all = @(Ports)
    $choices = if ($Port) { @($all | Where-Object Port -eq $Port) } else {
        @($all | Where-Object Id -Match '^USB\\VID_303A&PID_1001')
    }
    if (@($choices).Count -ne 1) {
        throw 'Could not select one physical USB port. Connect the C3, identify its PnP entry, then specify -Port COMn.'
    }
    $board = @($choices)[0]
    if ($board.Id -notmatch '^USB\\') { throw 'Expected a USB interface' }
    $property = $props | Where-Object { $_ -match '^runtime\.tools\.esptool_py\.path=' } | Select-Object -First 1
    if (-not $property) { throw 'Could not locate the board package esptool path' }
    $toolRoot = $property.Substring($property.IndexOf('=')+1)
    $esp = Get-ChildItem -LiteralPath $toolRoot -Filter esptool.exe -Recurse -File | Select-Object -First 1
    if (-not $esp) { throw 'esptool.exe not located. Chip identity is required before flashing.' }
    $chipCommand = if ((& $esp.FullName --help | Out-String) -match '\bchip-id\b') { 'chip-id' } else { 'chip_id' }
    $probe = & $esp.FullName --port $board.Port --baud 115200 $chipCommand
    if ($LASTEXITCODE -ne 0 -or ($probe -join ' ') -notmatch '(?i)(Chip (is|type:)\s+ESP32-C3|connected to ESP32-C3)') {
        throw 'C3 identity not confirmed; see BOOT/RESET steps in docs/troubleshooting.md'
    }
    Log ("Verified ESP32-C3 on " + $board.Port)
    Cli @('upload','-b',$fqbn,'-p',$board.Port,'--input-dir',(Join-Path $local 'build\01_serial_test'),
          (Join-Path $root 'tests\01_serial_test')) | Out-Host
    Log 'Upload PASS: 01_serial_test only'
    Start-Sleep -Milliseconds 1500
    $portName = $null
    $deadline = [DateTime]::UtcNow.AddSeconds(15)
    while (-not $portName -and [DateTime]::UtcNow -lt $deadline) {
        $seen = @(Ports | Where-Object {
            $_.Id -eq $board.Id -or ($board.Container -and $board.Container -ne ([guid]::Empty).ToString() -and $_.Container -eq $board.Container)
        })
        if ($seen.Count -eq 1) { $portName = $seen[0].Port } else { Start-Sleep -Milliseconds 300 }
    }
    if (-not $portName) { throw 'Uploaded board did not re-enumerate unambiguously' }
    $serial = New-Object System.IO.Ports.SerialPort $portName,115200,'None',8,'One'
    try {
        $serial.DtrEnable = $true
        $serial.RtsEnable = $false
        $serial.Open()
        $buffer = New-Object System.Text.StringBuilder
        $until = [DateTime]::UtcNow.AddSeconds(10)
        while ([DateTime]::UtcNow -lt $until) {
            [void]$buffer.Append($serial.ReadExisting())
            Start-Sleep -Milliseconds 80
        }
    } finally {
        if ($serial.IsOpen) { $serial.Close() }
        $serial.Dispose()
    }
    $capture = $buffer.ToString()
    $capturePath = Join-Path $local 'serial-capture.txt'
    [IO.File]::WriteAllText($capturePath,$capture)
    $hits = [regex]::Matches($capture,'(?m)^ESP32 is working!\r?$').Count
    if ($hits -lt 2) { throw "Serial unverified ($hits complete matching lines). See $capturePath" }
    Log "Serial PASS at 115200 on $portName; $hits matching lines in 10 seconds; capture: $capturePath"
} catch {
    Log ("Stopped: " + $_.Exception.Message)
    throw
}
