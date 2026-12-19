---
description: Read-only Windows diagnostic sweep - one PowerShell telemetry dump + interpretation, report-only (never changes settings/services)
---

You are running **`/pc-triage`**: a **read-only, report-only** Windows 11 first-pass hardware/OS diagnostic. The user's machine is misbehaving (no sound, apps dead, crashes, slowness, no internet) and you will run a bounded read-only PowerShell telemetry sweep, interpret it, and **propose** fixes as text for the user to run. You never change a setting, service, device, or driver yourself.

Provenance: a real incident where **all** sound + YouTube + games went silent while Windows sound settings "looked untouched" - root cause was an **NVIDIA Broadcast virtual audio device left as the default playback endpoint**. A manual PowerShell sweep localized it in 3 rounds. This command generalizes that first pass; the probes are tuned to surface the whole "a virtual/ghost device or a silent config drift is the culprit even though the obvious settings look fine" class, not just gross failures.

## The safety contract (the reason this command exists)

**This command's ONLY actions are reads.** Every command in the two sweep blocks below is a `Get-*` / `Test-*` / `Test-Path` / `Resolve-DnsName` / registry read / `Test-Connection` (diagnostic ICMP echo). None of them mutate state.

- **The rule is categorical: no command that changes state reaches the machine as triage.** The following list is *illustrative, not exhaustive* - a mutating verb's absence from it is NOT permission. You MUST NOT emit or run, among others: `Set-*`, `Stop-*`, `Start-*`, `Restart-*`, `Remove-*`, `Disable-*`, `Enable-*`, `Clear-*`, `New-*`, `Repair-*`, `Reset-*`, `Rename-*`, `Suspend-*`, `Add-*`/`Write-*` (e.g. `Write-EventLog`), `Invoke-CimMethod`/`Invoke-WmiMethod` (they call state-changing methods), `Format-Volume`, `sfc`, `dism`, `chkdsk` with a fix flag, `netsh ... set`, `pnputil -i`, `reg add`/`reg delete`, `bcdedit`, or any registry write. (`Format-Table`/`Format-List` are display-only and fine.)
- **Run the sweep blocks verbatim.** Do not splice extra commands into them. If you need a deeper look, add another **read-only** probe as its own labeled step and say why.
- **Fixes are proposed, never applied.** After interpreting, you PROPOSE the fix as a command **for the user to run themselves**, with one line on what it does and why. Even if the fix is read-safe, the default is: the user runs it. Only run a remediation yourself if the user **explicitly** tells you to in that turn ("yes, you do it") - and even then, never a destructive one (disk repair, driver reinstall, registry edit) without a second explicit confirm.
- A clean sweep is a valid result. "Nothing in these probes is abnormal - the fault is likely outside this first pass" is a real, useful answer. Do not manufacture a root cause.

## Step 0 - Anchor on the symptom first

Before running anything, get (or confirm) from the user in one line: **what broke, and roughly when** (e.g. "no sound since this morning", "random reboots this week", "everything slow since a Windows update"). The onset time decides which event windows matter and which section to weight. If they already said it, don't re-ask - just restate your understanding in one line and proceed.

## Step 1 - Run Block 1 (state & config)

Run this whole block via the PowerShell tool (Windows PowerShell 5.1, non-elevated is fine). It is the fast read that localizes the config-drift class (the motivating incident lands here). ASCII-only; runs in well under a minute.

```powershell
# /pc-triage BLOCK 1 - state & config (READ-ONLY)
$ErrorActionPreference = 'SilentlyContinue'
$virt = 'NVIDIA Broadcast|Virtual|VB-Audio|VB-CABLE|CABLE|Voicemeeter|Steam Streaming|Wave Link|VAC|Synchronous Audio Router'

Write-Output "######## SYSTEM / UPTIME / PENDING-REBOOT ########"
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
if ($os) {
  $up = (Get-Date) - $os.LastBootUpTime
  [PSCustomObject]@{ Computer=$cs.Name; OS=$os.Caption; Build=$os.BuildNumber; LastBoot=$os.LastBootUpTime; UptimeDays=[math]::Round($up.TotalDays,2); InstalledRAM_GB=[math]::Round($cs.TotalPhysicalMemory/1GB,1) } | Format-List
}
$cbs = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
$wu  = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
$rip = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootInProgress'
[PSCustomObject]@{ CBS_RebootPending=$cbs; WU_RebootRequired=$wu; CBS_RebootInProgress=$rip } | Format-List
$pfro = (Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager' -Name PendingFileRenameOperations).PendingFileRenameOperations
if ($pfro) { $p = @($pfro | Where-Object { $_ -and $_.Trim() -ne '' }); Write-Output ("PendingFileRenames (lines, 2 per rename): " + $p.Count) } else { Write-Output "PendingFileRenames: none" }
Write-Output "-- Last 5 hotfixes --"
Get-HotFix | Sort-Object @{Expression={ if ($_.InstalledOn) { $_.InstalledOn } else { [datetime]::MinValue } }} -Descending | Select-Object -First 5 HotFixID, InstalledOn, Description | Format-Table -AutoSize

Write-Output "######## MEMORY / CPU ########"
if ($os) {
  $usedPct = 0
  if ($os.TotalVisibleMemorySize) { $usedPct = [math]::Round((($os.TotalVisibleMemorySize - $os.FreePhysicalMemory)/$os.TotalVisibleMemorySize)*100) }
  [PSCustomObject]@{ TotalRAM_MB=[math]::Round($os.TotalVisibleMemorySize/1KB); FreeRAM_MB=[math]::Round($os.FreePhysicalMemory/1KB); RAM_Used_Pct=$usedPct; CommitLimit_MB=[math]::Round($os.TotalVirtualMemorySize/1KB); Committed_MB=[math]::Round(($os.TotalVirtualMemorySize - $os.FreeVirtualMemory)/1KB); Processes=$os.NumberOfProcesses } | Format-List
}
Write-Output "-- Top 6 processes by memory --"
Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 6 Name, Id, @{N='WS_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}}, @{N='CPU_s';E={ if ($_.CPU) { [math]::Round($_.CPU,1) } else { 0 } }} | Format-Table -AutoSize
Write-Output "-- Instant CPU load --"
Get-CimInstance Win32_Processor | Select-Object Name, LoadPercentage, NumberOfLogicalProcessors, CurrentClockSpeed, MaxClockSpeed | Format-List

Write-Output "######## AUDIO ########"
Write-Output "-- Audio services (both must be Running) --"
Get-Service Audiosrv,AudioEndpointBuilder | Select-Object Name,Status,StartType | Format-Table -AutoSize
Write-Output "-- Render endpoints: state decoded, virtual flagged (KEY probe for the default-device class) --"
$base = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render'
Get-ChildItem $base | ForEach-Object {
  $ds = (Get-ItemProperty $_.PSPath).DeviceState
  $fn = (Get-ItemProperty "$($_.PSPath)\Properties").'{a45c254e-df1c-4efd-8020-67d146a850e0},2'
  $low = ($ds -band 0xF)
  $state = @{1='ACTIVE';2='DISABLED';4='NOTPRESENT';8='UNPLUGGED'}[$low]
  if (-not $state) { $state = "raw:$ds" }
  [PSCustomObject]@{ Name=$fn; State=$state; Virtual=([bool]($fn -match $virt)) }
} | Where-Object { $_.Name } | Sort-Object State,Virtual | Format-Table -AutoSize
Write-Output "-- Sound devices (CIM; virtual flagged) --"
Get-CimInstance Win32_SoundDevice | ForEach-Object { [PSCustomObject]@{ Name=$_.Name; Status=$_.Status; Virtual=([bool]($_.Name -match $virt)) } } | Sort-Object Virtual -Descending | Format-Table -AutoSize
Write-Output "-- Audio/media PnP endpoints (scan Status for Error/Unknown/Degraded) --"
Get-PnpDevice -Class AudioEndpoint,MEDIA | Sort-Object Status,Class | Select-Object -First 30 Status,Class,FriendlyName | Format-Table -AutoSize

Write-Output "######## GPU / DISPLAY ########"
Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, @{N='DriverDate';E={ try { [System.Management.ManagementDateTimeConverter]::ToDateTime($_.DriverDate) } catch { $_.DriverDate } }}, CurrentHorizontalResolution, CurrentVerticalResolution, CurrentRefreshRate, @{N='CMErr';E={$_.ConfigManagerErrorCode}} | Format-List
Get-PnpDevice -Class Display | Select-Object Status, FriendlyName, @{N='Problem';E={$_.Problem}} | Format-Table -AutoSize

Write-Output "######## STORAGE ########"
Get-PhysicalDisk | Select-Object FriendlyName, MediaType, BusType, @{N='SizeGB';E={[math]::Round($_.Size/1GB,1)}}, HealthStatus, OperationalStatus | Format-Table -AutoSize
Get-Volume | Where-Object { $_.DriveLetter } | ForEach-Object {
  $pct = 0; if ($_.Size -gt 0) { $pct = [math]::Round(($_.SizeRemaining/$_.Size)*100,1) }
  $low = 'no'; if ($pct -lt 10) { $low = 'LOW' }
  [PSCustomObject]@{ Drive=$_.DriveLetter; FS=$_.FileSystemType; Health=$_.HealthStatus; FreeGB=[math]::Round($_.SizeRemaining/1GB,1); SizeGB=[math]::Round($_.Size/1GB,1); FreePct=$pct; LowSpace=$low }
} | Format-Table -AutoSize

Write-Output "######## NETWORK ########"
Get-NetAdapter -IncludeHidden | Sort-Object Virtual, Status | Select-Object -First 20 Name, InterfaceDescription, Status, Virtual, LinkSpeed | Format-Table -AutoSize
Get-NetIPConfiguration | Where-Object { $_.IPv4Address -or $_.IPv4DefaultGateway } | Select-Object InterfaceAlias, @{N='IPv4';E={($_.IPv4Address.IPAddress) -join ','}}, @{N='Gateway';E={$_.IPv4DefaultGateway.NextHop}}, @{N='DNS';E={ ($_.DNSServer | Where-Object { $_.AddressFamily -eq 2 } | ForEach-Object { $_.ServerAddresses }) -join ',' }} | Format-Table -AutoSize
$gw = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | Select-Object -First 1).IPv4DefaultGateway.NextHop
if ($gw) { if (Test-Connection -ComputerName $gw -Count 2 -Quiet) { Write-Output "Gateway $gw : REACHABLE" } else { Write-Output "Gateway $gw : FAILED (may be ICMP-blocked; cross-check public + DNS)" } } else { Write-Output "Gateway: NONE CONFIGURED" }
if (Test-Connection -ComputerName 1.1.1.1 -Count 2 -Quiet) { Write-Output "Public 1.1.1.1: REACHABLE" } else { Write-Output "Public 1.1.1.1: FAILED" }
foreach ($h in @('www.google.com','www.youtube.com')) { $r = Resolve-DnsName -Name $h -Type A | Where-Object { $_.IPAddress } | Select-Object -First 1; if ($r) { Write-Output ("DNS $h -> " + $r.IPAddress) } else { Write-Output "DNS $h -> RESOLVE FAILED" } }

Write-Output "######## DEVICES / DRIVERS ########"
Write-Output "-- Problem devices (Device Manager yellow-bang: CM error != 0) --"
Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -ne 0 } | Sort-Object ConfigManagerErrorCode | Select-Object -First 25 @{N='Err';E={$_.ConfigManagerErrorCode}}, @{N='Class';E={$_.PNPClass}}, Name | Format-Table -AutoSize
Write-Output "-- Drivers published within last 30 days (recent change correlation) --"
$cut = (Get-Date).AddDays(-30)
Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DriverDate -ne $null -and $_.DriverDate -ge $cut } | Sort-Object DriverDate -Descending | Select-Object -First 20 @{N='DriverDate';E={$_.DriverDate.ToString('yyyy-MM-dd')}}, @{N='Class';E={$_.DeviceClass}}, DeviceName, @{N='Provider';E={$_.DriverProviderName}} | Format-Table -AutoSize
Write-Output "-- Startup programs (Run keys + Startup folder) --"
Get-CimInstance Win32_StartupCommand | Select-Object -First 30 Name, Location, Command | Format-Table -AutoSize
```

## Step 2 - Run Block 2 (event history) when crashes/instability are in play

Run Block 2 if the symptom involves **crashes, reboots, freezes, BSODs, or instability**, OR if Block 1 came back clean and you still need a cause. It reads recent Event Log history (bounded windows, capped). Two provider-filtering styles are used deliberately: a **single well-known provider** that always exists on Windows (Kernel-Power, WER-SystemErrorReporting, Service Control Manager) is named directly in the `FilterHashtable`; where **several providers** must match at once (GPU/WHEA, disk/NTFS) filtering is done **post-fetch** with `-match` so an absent provider name can't error. `$ErrorActionPreference='SilentlyContinue'` means a no-match query just yields an empty result and the `else` branch prints "none" - nothing throws.

```powershell
# /pc-triage BLOCK 2 - event history (READ-ONLY)
$ErrorActionPreference = 'SilentlyContinue'
$h72 = (Get-Date).AddHours(-72)

Write-Output "######## STABILITY / CRASHES ########"
Write-Output "-- Unexpected shutdown (Kernel-Power 41, 72h) --"
$kp = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Power'; Id=41; StartTime=$h72} -MaxEvents 10
if ($kp) { $kp | Select-Object -First 10 TimeCreated, Id, @{N='Detail';E={($_.Message -replace '\s+',' ')}} | Format-List } else { Write-Output "none in 72h" }
Write-Output "-- BSOD / BugCheck stop code (30d) --"
$bc = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-WER-SystemErrorReporting'; Id=1001; StartTime=(Get-Date).AddDays(-30)} -MaxEvents 8
if ($bc) { $bc | Select-Object -First 8 TimeCreated, @{N='StopCode';E={($_.Message -replace '\s+',' ')}} | Format-List } else { Write-Output "none in 30d" }
Write-Output "-- Service crashes/hangs (SCM 7031/7034/7000/7009, 72h) --"
$scm = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Service Control Manager'; Id=7031,7034,7000,7009; StartTime=$h72} -MaxEvents 15
if ($scm) { $scm | Select-Object -First 15 TimeCreated, Id, @{N='Service';E={($_.Message -replace '\s+',' ')}} | Format-List } else { Write-Output "none in 72h" }
Write-Output "-- App crashes (App Error 1000 / .NET 1026, 72h) --"
$ae = Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000,1026; StartTime=$h72} -MaxEvents 12
if ($ae) { $ae | Select-Object -First 12 TimeCreated, Id, ProviderName, @{N='Fault';E={ $m=($_.Message -replace '\s+',' '); $m.Substring(0,[Math]::Min(160,$m.Length)) }} | Format-List } else { Write-Output "none in 72h" }
Write-Output "-- Abnormal shutdown marker (System 6008, 7d) --"
$dss = Get-WinEvent -FilterHashtable @{LogName='System'; Id=6008; StartTime=(Get-Date).AddDays(-7)} -MaxEvents 8
if ($dss) { $dss | Select-Object -First 8 TimeCreated, @{N='Detail';E={($_.Message -replace '\s+',' ')}} | Format-List } else { Write-Output "none in 7d" }

Write-Output "######## GPU / DISPLAY EVENTS ########"
Write-Output "-- TDR display-driver reset (Event ID 4101, 72h) --"
$tdr = Get-WinEvent -FilterHashtable @{LogName='System'; Id=4101; StartTime=$h72} -MaxEvents 20
if ($tdr) { $tdr | Select-Object TimeCreated, ProviderName, @{N='Msg';E={($_.Message -replace '\s+',' ')}} | Format-List } else { Write-Output "none in 72h" }
Write-Output "-- GPU driver + WHEA hardware errors (72h; provider matched post-fetch) --"
$gpe = Get-WinEvent -FilterHashtable @{LogName='System'; Level=1,2,3; StartTime=$h72} -MaxEvents 300 | Where-Object { $_.ProviderName -match 'nvlddmkm|amdkmdag|amdwddmg|igfx|igdkmd|WHEA|dxgkrnl' } | Select-Object -First 25
if ($gpe) { $gpe | Select-Object TimeCreated, @{N='Lvl';E={$_.LevelDisplayName}}, Id, ProviderName | Format-Table -AutoSize } else { Write-Output "none in 72h" }

Write-Output "######## STORAGE EVENTS ########"
Write-Output "-- Disk / NTFS errors (72h; provider matched post-fetch) --"
$dse = Get-WinEvent -FilterHashtable @{LogName='System'; Level=1,2,3; StartTime=$h72} -MaxEvents 300 | Where-Object { $_.ProviderName -match 'disk|Ntfs|volmgr|storahci|stornvme|Microsoft-Windows-Disk' } | Select-Object -First 25
if ($dse) { $dse | Select-Object TimeCreated, ProviderName, Id, LevelDisplayName, @{N='Msg';E={ ($_.Message -split "`n")[0] }} | Format-Table -AutoSize } else { Write-Output "none in 72h" }

Write-Output "######## AUDIO SERVICE EVENTS ########"
Write-Output "-- Audio service crashes/stops (System, 72h) --"
$aue = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Service Control Manager'; StartTime=$h72} -MaxEvents 60 | Where-Object { $_.Message -match 'Audiosrv|AudioEndpointBuilder|Windows Audio' } | Select-Object -First 15
if ($aue) { $aue | Select-Object TimeCreated, Id, @{N='Msg';E={($_.Message -replace '\s+',' ')}} | Format-List } else { Write-Output "none in 72h" }
```

## Step 2b - Optional elevated deep reads (only if storage or audio is the suspect and came back thin)

Two read-only data sources return **empty when run non-elevated**, so they are deliberately kept OUT of Blocks 1-2 (the default sweep needs no admin): SSD/HDD **reliability counters** (wear / temperature / cumulative read-write errors) and the **audio Operational log** (endpoint-change history). If storage or audio is your suspect and the non-elevated sweep was thin there, have the user run the matching probe below in an **elevated** PowerShell (Start > type "PowerShell" > right-click > Run as administrator). Both are read-only.

```powershell
# Elevated (admin) - SSD/HDD reliability counters (READ-ONLY). Wear near 100, high Temp_C, or rising ReadErr/WriteErr = a drive going bad.
Get-PhysicalDisk | ForEach-Object {
  $d = $_; $rc = $d | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue
  if ($rc) { [PSCustomObject]@{ Disk=$d.FriendlyName; Wear=$rc.Wear; Temp_C=$rc.Temperature; PowerOnHrs=$rc.PowerOnHours; ReadErr=$rc.ReadErrorsTotal; WriteErr=$rc.WriteErrorsTotal } }
} | Format-Table -AutoSize
```

```powershell
# Elevated (admin) - audio endpoint-change history, last 72h (READ-ONLY). A default-endpoint switch timestamped at the onset - especially naming a virtual device - pins the cause.
Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Audio/Operational'; StartTime=(Get-Date).AddHours(-72)} -MaxEvents 40 -ErrorAction SilentlyContinue | Select-Object -First 25 TimeCreated, Id, LevelDisplayName, Message | Format-Table -AutoSize -Wrap
```

## Step 3 - Interpret (section by section)

Read each section against these signatures. **Weight the section the symptom points to**; treat the rest as ruling-in / ruling-out.

| Section | Healthy | Red flag -> what it means |
|---|---|---|
| **System / pending-reboot** | All reboot flags `False`; uptime hours-to-days | Any flag `True` (esp. with multi-day uptime) = a restart is owed and is a leading cause of diffuse "everything's weird". Note: Win11 **Fast Startup** means a *Shut down* may not clear it - the fix is **Restart** |
| **Memory / CPU** | RAM_Used_Pct < ~85; Committed well below CommitLimit | RAM/commit near 100% = starvation (apps won't launch/hang). A single unexpected process dominating WS or CPU = leak/runaway (name it) |
| **Audio - render endpoints** | Expected physical output `ACTIVE`; any virtual endpoint is not the one audio is routed to | **A `Virtual=True` endpoint `ACTIVE` is the prime suspect - the motivating incident is a virtual sink set as default while the real speakers *stayed* `ACTIVE` (which is exactly why Settings "looked untouched"), so both-ACTIVE is the fingerprint, not a disabled real device.** Confirm which is the *default* in Settings > Sound (see caveat 1). Also red-flag: the only `ACTIVE` endpoint is virtual, or the real device is `DISABLED`/`UNPLUGGED` |
| **Audio - services** | Both `Running` | Either `Stopped`/`Disabled` = total silence regardless of device choice; Sound panel may look empty |
| **GPU / display** | Real GPU named, `CMErr` 0, plausible recent driver date | `Microsoft Basic Display Adapter` as primary (real driver failed to load); `CMErr`/`Problem` 43/31/28/22; driver date far older than a "just updated" claim = silent rollback |
| **Storage** | `HealthStatus Healthy`, every volume `LowSpace no` | `LowSpace LOW` on C: explains crashes/hangs/failed updates; `HealthStatus` Warning/Unhealthy or a missing expected disk = failing/dropping drive |
| **Network** | Real adapter `Up`; routable IPv4; gateway+public reachable; DNS resolves | Physical adapter down while a `Virtual=True` NIC is Up (route hijack); `169.254.x.x` (DHCP failed); public IPs reachable but DNS fails = DNS-only ("YouTube dead, net technically up") |
| **Devices / drivers** | No yellow-bang; no unexpected recent driver | Audio/USB/GPU device with CM error 28/31/37/39/43; a recently-dated MEDIA/AudioEndpoint driver landing at the onset; an audio-mixer/capture helper in Startup that re-asserts a virtual default |
| **Stability events** | All "none in window" | Kernel-Power 41 / 6008 = hard shutdowns (power/thermal if no 1001 stop code); 1001 = BSOD (stop code names the fault); SCM 7031/7034 names a crashed service (e.g. Audiosrv) |
| **GPU / storage events** | "none in window" | Repeated 4101 TDRs = unstable GPU driver/overheat; **any WHEA** (esp. uncorrectable) = hardware fault; disk 7/11/51/153 or Ntfs 55/137 = failing drive/cable even while it still mounts |

**Two standing caveats to state when relevant:**
1. **The current *default* audio endpoint is not readable read-only on stock Win11 5.1** (no non-admin cmdlet / no registry Role marker). The render-endpoints probe shows which endpoints are `ACTIVE` and which are `Virtual` - if a virtual endpoint is `ACTIVE` alongside a `DISABLED`/`UNPLUGGED` real one, that virtual device is the prime suspect, but confirm the actual default in **Settings > Sound**. The precise readout needs the third-party `AudioDeviceCmdlets` module (`Get-AudioDevice`) - recommend it as an optional confirm step, never assume it's installed.
2. **Admin-gated data:** the audio Operational log and storage reliability counters (SSD wear/temp/error totals) return empty non-elevated - which is why they live in **Step 2b**, not the default sweep. If storage/audio is the suspect and Blocks 1-2 were thin there, hand the user the matching **Step 2b** probe to run in an elevated PowerShell - do not require admin for the whole sweep.

**"All none / all healthy" is a signal, not a dead end:** it rules out the crash/hardware/starvation families and points at config drift (the audio default-endpoint class leaves the stability logs completely clean).

## Step 4 - Report + propose (never apply)

Deliver, in this order:
1. **One-line verdict** - the single most likely cause, or "no abnormality in this first pass".
2. **Evidence** - the exact section rows that support it (quote the values).
3. **Proposed fix - as a command for the user to run**, one line on what it does. Order by likelihood. For the motivating class: "Open Settings > Sound and set output to `<real device>`" or the `AudioDeviceCmdlets` confirm step.
4. **If admin-gated data was thin:** the one elevated re-run probe to get it.
5. **Ranked runners-up** if the top cause isn't certain.

Then **stop**. Do not apply a fix unless the user explicitly says to in that turn (and never a destructive one without a second confirm). This command's side effect is a report - nothing else.

## Symptom -> section quick map

- **No sound (settings look fine)** -> Audio render-endpoints + services; Devices (audio yellow-bang / recent driver / startup helper); Stability (Audiosrv SCM crash)
- **No internet / "YouTube dead"** -> Network (adapter -> IP/gateway/DNS -> reachability -> resolution, in that order)
- **Random reboots / crashes / BSOD** -> Block 2 Stability (41 / 1001 / 6008) + GPU/storage events (TDR / WHEA / disk)
- **Slow / laggy / apps won't launch** -> Memory/CPU; Storage low-space; then Stability
- **"Everything's weird" after an update** -> System pending-reboot + uptime (Fast-Startup caveat); recent drivers
- **A device stopped working** -> Devices problem-list (CM error code) + GPU/display status

## Hard rules

- **Read-only, report-only.** No mutating verb reaches the machine as triage. Fixes are proposed for the user to run; you apply one only on explicit per-turn say-so, never a destructive one without a second confirm.
- **Run the blocks verbatim**; add only labeled read-only probes, with a reason.
- **Windows-only** (PowerShell 5.1). If the machine isn't Windows, say so and stop.
- **Don't manufacture a cause.** A clean sweep is a valid, useful result.
