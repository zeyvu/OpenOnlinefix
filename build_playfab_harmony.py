#!/usr/bin/env python3
"""Build PlayFab Harmony Bypass DLL.

Generates a managed C# DLL that uses Harmony (already shipped with many Unity games)
to patch PlayFabClientAPI.LoginWithSteam -> LoginWithCustomID.

Requires: 0Harmony.dll and PlayFab.dll in game's Managed folder.
Injection: via Mono doorstop, BepInEx, or our native PlayFabBypass.dll loader.

Usage:
    python -I build_playfab_harmony.py
    python -I build_playfab_harmony.py --deploy "C:\\Games\\corekeeper\\steamapps\\common\\Core_Keeper"
"""

import subprocess
import sys
import shutil
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
BUILD_DIR = SCRIPT_DIR / "build"
BUILD_DIR.mkdir(exist_ok=True)

CS_SOURCE = r"""
using System;
using System.Reflection;
using HarmonyLib;

namespace PlayFabHarmonyBypass
{
    public static class PlayFabPatcher
    {
        private static Harmony _harmony;
        private static bool _patched;

        public static void Init()
        {
            if (_patched) return;
            try
            {
                _harmony = new Harmony("com.openonlinefix.playfab.bypass");
                var clientApi = FindPlayFabClientAPI();
                if (clientApi == null)
                {
                    Log("PlayFabClientAPI not found in loaded assemblies");
                    return;
                }

                var loginSteam = clientApi.GetMethod("LoginWithSteam",
                    BindingFlags.Public | BindingFlags.Static);
                if (loginSteam == null)
                {
                    Log("LoginWithSteam method not found");
                    return;
                }

                var prefix = typeof(LoginWithSteamPatch).GetMethod("Prefix",
                    BindingFlags.Public | BindingFlags.Static);
                _harmony.Patch(loginSteam, new HarmonyMethod(prefix));
                _patched = true;
                Log("Patched LoginWithSteam -> LoginWithCustomID redirect");
            }
            catch (Exception ex)
            {
                Log("Patch failed: " + ex.Message);
            }
        }

        private static Type FindPlayFabClientAPI()
        {
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
            {
                if (asm.GetName().Name == "PlayFab" ||
                    asm.GetName().Name.Contains("PlayFab"))
                {
                    var t = asm.GetType("PlayFab.PlayFabClientAPI");
                    if (t != null) return t;
                }
            }
            return null;
        }

        private static void Log(string msg)
        {
            try
            {
                var path = System.IO.Path.Combine(
                    System.IO.Path.GetDirectoryName(
                        System.Diagnostics.Process.GetCurrentProcess().MainModule.FileName),
                    "playfab_harmony.log");
                System.IO.File.AppendAllText(path,
                    $"[PlayFabHarmony] {DateTime.Now:HH:mm:ss} {msg}\n");
            }
            catch { }
        }
    }

    public static class LoginWithSteamPatch
    {
        public static bool Prefix(object request, object onSuccess,
            object onError, object customData, object extraHeaders)
        {
            try
            {
                Log("LoginWithSteam intercepted, redirecting to LoginWithCustomID");

                var clientApi = request.GetType().Assembly.GetType("PlayFab.PlayFabClientAPI");
                if (clientApi == null)
                {
                    Log("Cannot find PlayFabClientAPI for redirect");
                    return true;
                }

                var loginCustom = clientApi.GetMethod("LoginWithCustomID",
                    BindingFlags.Public | BindingFlags.Static);
                if (loginCustom == null)
                {
                    Log("LoginWithCustomID not found");
                    return true;
                }

                var reqType = request.GetType().Assembly.GetType(
                    "PlayFab.ClientModels.LoginWithCustomIDRequest");
                if (reqType == null)
                {
                    Log("LoginWithCustomIDRequest type not found");
                    return true;
                }

                var reqObj = Activator.CreateInstance(reqType);

                string hwid = Environment.MachineName + "_OFBypass";
                var customIdProp = reqType.GetProperty("CustomId");
                if (customIdProp != null)
                    customIdProp.SetValue(reqObj, hwid);

                var createAccProp = reqType.GetProperty("CreateAccount");
                if (createAccProp != null)
                    createAccProp.SetValue(reqObj, (bool?)true);

                loginCustom.Invoke(null, new[] { reqObj, onSuccess, onError,
                    customData, extraHeaders });
                Log($"LoginWithCustomID called with CustomId={hwid}");
                return false;
            }
            catch (Exception ex)
            {
                Log("Redirect failed: " + ex.Message);
                return true;
            }
        }

        private static void Log(string msg)
        {
            try
            {
                var path = System.IO.Path.Combine(
                    System.IO.Path.GetDirectoryName(
                        System.Diagnostics.Process.GetCurrentProcess().MainModule.FileName),
                    "playfab_harmony.log");
                System.IO.File.AppendAllText(path,
                    $"[PlayFabHarmony] {DateTime.Now:HH:mm:ss} {msg}\n");
            }
            catch { }
        }
    }
}
"""


def find_csc():
    """Find csc.exe from Visual Studio."""
    import glob
    patterns = [
        r"C:\Program Files\Microsoft Visual Studio\*\*\MSBuild\Current\Bin\Roslyn\csc.exe",
    ]
    for p in patterns:
        for f in glob.glob(p):
            return f
    return None


def build(game_dir=None):
    cs_path = BUILD_DIR / "PlayFabHarmonyBypass.cs"
    cs_path.write_text(CS_SOURCE, encoding='utf-8')
    print(f"[+] Generated {cs_path}")

    csc = find_csc()
    if not csc:
        print("[-] csc.exe not found")
        return False

    # Find 0Harmony.dll and PlayFab.dll references
    harmony_ref = None
    playfab_ref = None

    if game_dir:
        managed = Path(game_dir)
        for p in managed.rglob("0Harmony.dll"):
            harmony_ref = p
            break
        for p in managed.rglob("PlayFab.dll"):
            if "Managed" in str(p):
                playfab_ref = p
                break

    if not harmony_ref:
        # Try Core Keeper as default
        ck = Path(r"C:\Games\corekeeper\steamapps\common\Core_Keeper\CoreKeeper_Data\Managed")
        if (ck / "0Harmony.dll").exists():
            harmony_ref = ck / "0Harmony.dll"
        if (ck / "PlayFab.dll").exists():
            playfab_ref = ck / "PlayFab.dll"

    if not harmony_ref:
        print("[-] 0Harmony.dll not found. Need a game with Harmony installed.")
        return False

    # Find netstandard.dll and mscorlib.dll for Unity targets
    managed_dir = harmony_ref.parent
    netstandard = managed_dir / "netstandard.dll"
    mscorlib = managed_dir / "mscorlib.dll"

    refs = f'/reference:"{harmony_ref}"'
    if playfab_ref:
        refs += f' /reference:"{playfab_ref}"'
    if netstandard.exists():
        refs += f' /reference:"{netstandard}" /nostdlib+'
    if mscorlib.exists():
        refs += f' /reference:"{mscorlib}"'

    dll_path = BUILD_DIR / "PlayFabHarmonyBypass.dll"
    cmd = f'"{csc}" /nologo /target:library /optimize+ {refs} /out:"{dll_path}" "{cs_path}"'

    print(f"[*] Compiling PlayFabHarmonyBypass.dll...")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"[-] Compile failed:\n{r.stdout}\n{r.stderr}")
        return False

    if dll_path.exists():
        print(f"[+] Built {dll_path} ({dll_path.stat().st_size:,} bytes)")
        return True
    return False


def deploy(game_dir):
    dll_path = BUILD_DIR / "PlayFabHarmonyBypass.dll"
    if not dll_path.exists():
        print("[-] PlayFabHarmonyBypass.dll not found, build first")
        return

    # Find Managed folder
    managed = None
    for p in Path(game_dir).rglob("0Harmony.dll"):
        managed = p.parent
        break
    if not managed:
        for p in Path(game_dir).rglob("PlayFab.dll"):
            if "Managed" in str(p):
                managed = p.parent
                break
    if not managed:
        print("[-] No Managed folder found")
        return

    dest = managed / "PlayFabHarmonyBypass.dll"
    shutil.copy2(str(dll_path), str(dest))
    print(f"[+] Deployed to {dest}")

    # Update dlllist.txt if exists
    dlllist = Path(game_dir) / "dlllist.txt"
    if dlllist.exists():
        content = dlllist.read_text()
        if "PlayFabHarmonyBypass" not in content:
            # Add as managed assembly load hint
            print(f"[*] Note: PlayFabHarmonyBypass.dll needs to be loaded via Mono.")
            print(f"    Either BepInEx/doorstop or our native PlayFabBypass.dll can inject it.")


if __name__ == "__main__":
    game_dir = None
    deploy_flag = False
    for i, arg in enumerate(sys.argv[1:], 1):
        if arg == "--deploy" and i < len(sys.argv) - 1:
            deploy_flag = True
            game_dir = sys.argv[i + 1]
        elif not arg.startswith("--"):
            game_dir = arg

    if build(game_dir):
        if deploy_flag and game_dir:
            deploy(game_dir)
