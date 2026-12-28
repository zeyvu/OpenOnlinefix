# Deploy custom emu DLLs to all game locations
# Usage: .\deploy_emu.ps1
# Builds both x64 and x86, then copies to all known game paths

$buildDir = "D:\ooo\decompiled\python_reconstruction\build\custom_emu_build"
$x64dll = "$buildDir\steam_api64.dll"
$x86dll = "$buildDir\steam_api.dll"
$valve = "C:\Games\riskofrain2\steamapps\common\Risk_of_Rain_2\steam_api64_valve.dll"

# x64 targets
$x64_targets = @(
    "C:\Games\riskofrain2\steamapps\common\Risk_of_Rain_2\steam_api64.dll",
    "C:\Games\golfwithyourfriends\steamapps\common\Golf_With_Your_Friends\Golf With Your Friends_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\ultimatechickenhorse\steamapps\common\Ultimate_Chicken_Horse\UltimateChickenHorse_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\payday2\steamapps\common\PAYDAY_2\steam_api64.dll",
    "C:\Games\factorio\steamapps\common\Factorio\bin\x64\steam_api64.dll",
    "C:\Games\movingout2\steamapps\common\Moving_Out_2\mo2_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\phasmophobia\steamapps\common\Phasmophobia\steam_api64.dll",
    "C:\Games\plateup\steamapps\common\PlateUp\PlateUp\PlateUp_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\domekeeper\steamapps\common\Dome_Keeper\steam_api64.dll",
    "C:\Games\deeprockgalactic\steamapps\common\Deep_Rock_Galactic\Engine\Binaries\ThirdParty\Steamworks\Steamv151\Win64\steam_api64.dll",
    "C:\Games\satisfactory\steamapps\common\Satisfactory\Engine\Binaries\ThirdParty\Steamworks\Steamv157\Win64\steam_api64.dll",
    "C:\Games\rvthereyet\steamapps\steamapps\common\RV_There_Yet\Engine\Binaries\ThirdParty\Steamworks\Steamv16\Win64\steam_api64.dll",
    "C:\Games\repo\steamapps\common\REPO\REPO_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\valheim\steamapps\common\Valheim\valheim_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\corekeeper\steamapps\common\Core_Keeper\CoreKeeper_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\breadandfred\steamapps\common\Bread__Fred\steam_api64.dll",
    "C:\Games\gangbeasts\steamapps\common\Gang_Beasts\Gang Beasts_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\stardewvalley\steamapps\common\Stardew_Valley\steam_api64.dll",
    "C:\Games\projectzomboid\steamapps\common\Project_Zomboid\steam_api64.dll",
    "C:\Games\moonsweepers\steamapps\common\Moon_Sweepers\MoonSweepers_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\gamble\steamapps\common\Gamble\Gamble_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\barotrauma\steamapps\common\Barotrauma\steam_api64.dll",
    "C:\Games\lethalcompany\steamapps\steamapps\common\Lethal_Company\steam_api64.dll",
    "C:\Games\lethalcompany\steamapps\steamapps\common\Lethal_Company\Lethal Company_Data\Plugins\x86_64\steam_api64.dll",
    "C:\Games\portal2\steamapps\common\Portal_2\bin\win64\steam_api64.dll",
    "C:\Games\theforest\steamapps\common\The_Forest\steam_api64.dll",
    "C:\Games\theforest\steamapps\common\The_Forest\TheForest_Data\Plugins\steam_api64.dll",
    "C:\Games\ravenswatch\steamapps\common\Ravenswatch\steam_api64.dll",
    "C:\Games\necesse\steamapps\common\Necesse\steam_api64.dll",
    "C:\Games\teardown\steamapps\common\Teardown\steam_api64.dll",
    "C:\Games\defilade\steamapps\common\Defilade\steam_api64.dll",
    "C:\Games\stickfight\steamapps\common\Stick_Fight_The_Game\StickFight_Data\Plugins\steam_api64.dll"
)

# x86 targets
$x86_targets = @(
    "C:\Games\overcooked\steamapps\common\Overcooked\steam_api.dll",
    "C:\Games\overcooked\steamapps\common\Overcooked\Overcooked_Data\Plugins\steam_api.dll",
    "C:\Games\rivalsofaether2\steamapps\common\Rivals_of_Aether\steam_api.dll",
    "C:\Games\terraria\steamapps\common\Terraria\steam_api.dll"
)

Write-Host "=== Deploying x64 DLL ($((Get-Item $x64dll).Length) bytes) ===" -ForegroundColor Cyan
$ok = 0; $fail = 0; $skip = 0
foreach ($t in $x64_targets) {
    $dir = Split-Path $t
    if (Test-Path $dir) {
        try { Copy-Item $x64dll $t -Force -ErrorAction Stop; $ok++ }
        catch { Write-Host "FAIL: $t - $_" -ForegroundColor Red; $fail++ }
    } else {
        $skip++
    }
}
Write-Host "x64: $ok deployed, $fail failed, $skip skipped" -ForegroundColor Green

Write-Host "`n=== Deploying x86 DLL ($((Get-Item $x86dll).Length) bytes) ===" -ForegroundColor Cyan
$ok86 = 0; $fail86 = 0; $skip86 = 0
foreach ($t in $x86_targets) {
    $dir = Split-Path $t
    if (Test-Path $dir) {
        try { Copy-Item $x86dll $t -Force -ErrorAction Stop; $ok86++ }
        catch { Write-Host "FAIL: $t - $_" -ForegroundColor Red; $fail86++ }
    } else {
        $skip86++
    }
}
Write-Host "x86: $ok86 deployed, $fail86 failed, $skip86 skipped" -ForegroundColor Green

Write-Host "`nTotal: $($ok + $ok86) deployed" -ForegroundColor Cyan
