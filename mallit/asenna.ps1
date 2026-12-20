# Kääntää junamallit MSFS 2024 -paketiksi ja asentaa sen Community-kansioon.
param([string]$nimi = 'harraste-suomi-junat', [string]$juuri = $PSScriptRoot,
      [string]$community = $env:KISKOILLA_COMMUNITY)
$ErrorActionPreference = 'Stop'
$sdk = if ($env:MSFS2024_SDK) { $env:MSFS2024_SDK } else { 'C:\MSFS 2024 SDK' }
$tool = Join-Path $sdk 'Tools\bin\fspackagetool.exe'
if (-not (Test-Path $tool)) { Write-Host "MSFS 2024 SDK puuttuu: $tool. Asenna se tai aseta MSFS2024_SDK."; exit 1 }
if (-not $community) {  # simun oma asetustiedosto: Steam ja Microsoft Store
    foreach ($c in "$env:APPDATA\Microsoft Flight Simulator 2024\UserCfg.opt", "$env:LOCALAPPDATA\Packages\Microsoft.Limitless_*\LocalCache\UserCfg.opt") {
        $m = Select-String -Path $c -Pattern 'InstalledPackagesPath\s+"([^"]+)"' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($m) { $community = Join-Path $m.Matches[0].Groups[1].Value 'Community'; break }
    }
}
if (-not $community -or -not (Test-Path $community)) { Write-Host 'Community-kansiota ei löydy. Aseta KISKOILLA_COMMUNITY.'; exit 1 }
Set-Location $juuri
if (Get-Process -Name 'FlightSimulator2024' -ErrorAction SilentlyContinue) {
    Write-Host 'Sulje ensin Flight Simulator 2024. Kääntäjä ei toimi simun ollessa auki.'
    exit 2
}
$valmis = Join-Path $juuri "Packages\$nimi"
if (Test-Path $valmis) { Remove-Item $valmis -Recurse -Force }
$ErrorActionPreference = 'Continue'
& $tool 'junat-project.xml' -nopause -forcesteam -rebuild
$ErrorActionPreference = 'Stop'
# Kääntäjä voi palata ennen kuin sen käynnistämä simu on valmis.
$raja = (Get-Date).AddMinutes(25)
Start-Sleep 5
while ((Get-Process -Name 'FlightSimulator2024' -ErrorAction SilentlyContinue) -and (Get-Date) -lt $raja) { Start-Sleep 3 }
$puuttuu = @('manifest.json')
if (Test-Path (Join-Path $juuri 'PackageSources\scene')) { $puuttuu += Get-ChildItem (Join-Path $juuri 'PackageSources\scene') -Filter *.xml | ForEach-Object { "scenery\*\$($_.BaseName).bgl" } }
foreach ($m in (Get-ChildItem (Join-Path $juuri 'PackageSources\SimObjects\GroundVehicles') -Directory -ErrorAction SilentlyContinue).Name) {
    foreach ($t in 'sim.cfg', "model\${m}.xml", "model\${m}_LOD0.gltf", "model\${m}_LOD0.bin") { $puuttuu += "SimObjects\GroundVehicles\$m\$t" }
}
$puuttuu = $puuttuu | Where-Object { -not (Test-Path (Join-Path $valmis $_)) }
if ($puuttuu) {
    Write-Host 'Kääntäminen epäonnistui, mitään ei asennettu. Puuttuu:'
    $puuttuu | ForEach-Object { Write-Host "  $_" }
    exit 1
}
# Kääntäjä ei aina kirjoita tiedostoluetteloa, joten se tehdään tässä.
$sisalto = @(Get-ChildItem $valmis -Recurse -File | Where-Object { $_.Name -notin 'layout.json', 'manifest.json' } | ForEach-Object {
    [ordered]@{ path = $_.FullName.Substring($valmis.Length + 1).Replace('\', '/').ToLowerInvariant()
                size = $_.Length; date = $_.LastWriteTimeUtc.ToFileTimeUtc() } })
$json = [ordered]@{ content = $sisalto } | ConvertTo-Json -Depth 4
[IO.File]::WriteAllText((Join-Path $valmis 'layout.json'), $json)
$kohde = Join-Path $community $nimi
if (Test-Path $kohde) { Remove-Item $kohde -Recurse -Force }
Copy-Item $valmis $kohde -Recurse
Write-Host "Asennettu: $kohde"
