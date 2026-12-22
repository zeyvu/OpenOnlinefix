"""
test_all_games.py - Automated batch testing for all known games.

Builds DLLs, deploys to games, launches briefly, checks logs, reports results.
"""

import os
import sys
import json
import time
import subprocess
import argparse
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
GAMES_CONFIG = SCRIPT_DIR / "games.json"
STEAM_COMMON = Path(r"C:\Games\steamapps\common")
STEAM_COMMON_ALT = Path(r"C:\Program Files (x86)\Steam\steamapps\common")
GAMES_ROOT = Path(r"C:\Games")

KNOWN_GAMES = {
    "Moon Sweepers":    {"appid": 5335510, "arch": "x64", "mode": "hook"},
    "How to Fish":      {"appid": 4001890, "arch": "x64", "mode": "hook"},
    "Stardew Valley":   {"appid": 413150,  "arch": "x64", "mode": "proxy"},
    "Teardown":         {"appid": 1167630, "arch": "x64", "mode": "proxy"},
    "Terraria":         {"appid": 105600,  "arch": "x86", "mode": "proxy"},
    "Lethal Company":   {"appid": 1966720, "arch": "x64", "mode": "hook"},
    "R.E.P.O":          {"appid": 3241660, "arch": "x64", "mode": "hook"},
    "Defilade":         {"appid": 5246700, "arch": "x64", "mode": "hook"},
    "The Forest":       {"appid": 242760,  "arch": "x64", "mode": "hook"},
    "Overcooked 2":     {"appid": 728880,  "arch": "x86", "mode": "hook"},
    "Core Keeper":      {"appid": 1621690, "arch": "x64", "mode": "hook"},
    "Phasmophobia":     {"appid": 739630,  "arch": "x64", "mode": "hook"},
    "Ravenswatch":      {"appid": 2071280, "arch": "x64", "mode": "proxy"},
    "RV There Yet":     {"appid": 3949040, "arch": "x64", "mode": "hook"},
    "Content Warning":  {"appid": 2881650, "arch": "x64", "mode": "hook"},
    "Gamble With Friends": {"appid": 3892270, "arch": "x64", "mode": "hook"},
    "Necesse":          {"appid": 1169040, "arch": "x64", "mode": "hook"},
    "Bread & Fred":     {"appid": 1607680, "arch": "x86", "mode": "hook"},
    "Factorio":         {"appid": 427520,  "arch": "x64", "mode": "hook"},
    "Project Zomboid":  {"appid": 108600,  "arch": "x64", "mode": "proxy"},
    "Hearts of Iron IV": {"appid": 394360, "arch": "x64", "mode": "proxy"},
}

FOLDER_ALIASES = {
    "Moon Sweepers": ["Moon Sweepers", "MoonSweepers"],
    "How to Fish": ["How to Fish"],
    "Stardew Valley": ["Stardew Valley"],
    "Teardown": ["Teardown"],
    "Terraria": ["Terraria"],
    "Lethal Company": ["Lethal Company"],
    "R.E.P.O": ["R.E.P.O", "REPO"],
    "Defilade": ["Defilade"],
    "The Forest": ["TheForest", "The Forest"],
    "Overcooked 2": ["Overcooked! 2", "Overcooked 2"],
    "Core Keeper": ["Core Keeper", "CoreKeeper", "Core_Keeper"],
    "Phasmophobia": ["Phasmophobia"],
    "Ravenswatch": ["Ravenswatch"],
    "RV There Yet": ["RV There Yet"],
    "Content Warning": ["Content Warning"],
    "Gamble With Friends": ["Gamble With Your Friends"],
    "Necesse": ["Necesse"],
    "Bread & Fred": ["Bread & Fred", "Bread and Fred"],
    "Factorio": ["Factorio"],
    "Project Zomboid": ["ProjectZomboid", "Project Zomboid"],
    "Hearts of Iron IV": ["Hearts of Iron IV"],
}


def find_game_dir(name):
    aliases = FOLDER_ALIASES.get(name, [name])
    # Standard Steam library paths
    for base in [STEAM_COMMON, STEAM_COMMON_ALT]:
        if not base.exists():
            continue
        for alias in aliases:
            candidate = base / alias
            if candidate.exists():
                return candidate
    # C:\Games\<shortname>\steamapps\common\<FolderName> pattern
    if GAMES_ROOT.exists():
        for sub in GAMES_ROOT.iterdir():
            if not sub.is_dir():
                continue
            common = sub / "steamapps" / "common"
            if not common.exists():
                continue
            for alias in aliases:
                candidate = common / alias
                if candidate.exists():
                    return candidate
            # Also try underscore variants
            for alias in aliases:
                underscore = alias.replace(" ", "_")
                candidate = common / underscore
                if candidate.exists():
                    return candidate
    return None


def find_game_exe(game_dir):
    exes = []
    for f in game_dir.iterdir():
        if f.suffix.lower() == ".exe" and f.is_file():
            fl = f.name.lower()
            if any(skip in fl for skip in [
                "unins", "crash", "setup", "redist", "vc_redist",
                "dxsetup", "dotnet", "ue4prereq", "unity"
            ]):
                continue
            exes.append(f)
    if len(exes) == 1:
        return exes[0]
    for exe in exes:
        if exe.stem.lower().replace(" ", "") in game_dir.name.lower().replace(" ", ""):
            return exe
    return exes[0] if exes else None


def check_log(game_dir):
    log_path = game_dir / "onlinefix.log"
    if not log_path.exists():
        for sub in game_dir.rglob("onlinefix.log"):
            log_path = sub
            break
    if not log_path.exists():
        return {"found": False}

    try:
        content = log_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return {"found": False}

    lines = content.strip().split("\n")
    import re
    result = {
        "found": True,
        "lines": len(lines),
        "init_complete": "Init complete" in content,
        "crash": "ACCESS_VIOLATION" in content or "EXCEPTION" in content,
        "goldberg": False,
        "callback_hooks": 0,
        "auth_failure": None,
    }

    for line in lines:
        ll = line.lower()
        if "goldberg" in ll and ("detected" in ll or "auto" in ll):
            result["goldberg"] = True
        m = re.search(r'(\d+)\s*callback\s*hook', line, re.IGNORECASE)
        if m:
            result["callback_hooks"] = int(m.group(1))
        if "hooks applied" in ll or "hook" in ll:
            m2 = re.search(r'(\d+)\s*hook', line, re.IGNORECASE)
            if m2 and "hooks" not in result:
                result["hooks"] = int(m2.group(1))
        if "customauthenticationfailed" in ll:
            result["auth_failure"] = "Photon CustomAuth"
        elif "permission_denied" in ll:
            result["auth_failure"] = "Permission Denied"
        elif "authentication" in ll and ("fail" in ll or "reject" in ll or "error" in ll):
            result["auth_failure"] = "Auth failure"

    if "hooks" not in result:
        hook_count = content.count("Hooked ")
        if hook_count > 0:
            result["hooks"] = hook_count

    return result


def run_test(name, info, args):
    game_dir = find_game_dir(name)
    result = {
        "name": name,
        "appid": info["appid"],
        "arch": info["arch"],
        "mode": info["mode"],
        "installed": False,
        "deployed": False,
        "launched": False,
        "log": {},
        "status": "not installed",
    }

    if not game_dir:
        return result
    result["installed"] = True
    result["path"] = str(game_dir)

    if args.dry_run:
        result["status"] = "dry run (would test)"
        return result

    if getattr(args, 'deploy_first', False):
        deploy_script = SCRIPT_DIR / "deploy_game.py"
        deploy_cmd = [
            sys.executable, "-I", str(deploy_script),
            str(game_dir),
            "--appid", str(info["appid"]),
            "--arch", info["arch"],
            "--force",
        ]
        if info["mode"] == "proxy":
            deploy_cmd.append("--proxy")

        try:
            sub = subprocess.run(deploy_cmd, capture_output=True, text=True, timeout=60)
            if sub.returncode == 0:
                result["deployed"] = True
            else:
                result["status"] = "deploy failed"
                result["deploy_error"] = sub.stderr[:200] if sub.stderr else sub.stdout[:200]
                return result
        except subprocess.TimeoutExpired:
            result["status"] = "deploy timeout"
            return result
        except Exception as e:
            result["status"] = f"deploy error: {e}"
            return result
    else:
        result["deployed"] = True

    if args.no_launch:
        result["status"] = "deployed (no launch)"
        return result

    exe = find_game_exe(game_dir)
    if not exe:
        result["status"] = "deployed (no exe found)"
        return result

    try:
        proc = subprocess.Popen(
            [str(exe)],
            cwd=str(game_dir),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        result["launched"] = True
        wait_time = args.wait or 10
        time.sleep(wait_time)

        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    except Exception as e:
        result["status"] = f"launch error: {e}"
        return result

    result["log"] = check_log(game_dir)

    if result["log"].get("crash"):
        result["status"] = "CRASH"
    elif result["log"].get("init_complete"):
        hooks = result["log"].get("hooks", "?")
        extra = ""
        if result["log"].get("goldberg"):
            cb = result["log"].get("callback_hooks", 0)
            extra += f", Goldberg/{cb}cb"
        if result["log"].get("auth_failure"):
            extra += f", {result['log']['auth_failure']}"
        result["status"] = f"OK ({hooks} hooks{extra})"
    elif result["log"].get("found"):
        result["status"] = "log found (no init)"
    else:
        result["status"] = "no log"

    return result


def print_results(results):
    print("\n" + "=" * 80)
    print(f"{'Game':<25} {'AppID':>8} {'Arch':<5} {'Mode':<6} {'Status'}")
    print("-" * 80)
    for r in results:
        marker = ""
        if r["status"].startswith("OK"):
            marker = "[+]"
        elif r["status"] == "CRASH":
            marker = "[!]"
        elif r["status"] == "not installed":
            marker = "[ ]"
        else:
            marker = "[*]"
        print(f"{marker} {r['name']:<22} {r['appid']:>8} {r['arch']:<5} {r['mode']:<6} {r['status']}")
    print("=" * 80)

    installed = sum(1 for r in results if r["installed"])
    deployed = sum(1 for r in results if r["deployed"])
    launched = sum(1 for r in results if r["launched"])
    ok = sum(1 for r in results if r["status"].startswith("OK"))
    crashed = sum(1 for r in results if r["status"] == "CRASH")
    print(f"\nInstalled: {installed}/{len(results)}, Deployed: {deployed}, "
          f"Launched: {launched}, OK: {ok}, Crashed: {crashed}")


def main():
    parser = argparse.ArgumentParser(description="Test all games with OpenOnlineFix")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would happen without deploying or launching")
    parser.add_argument("--no-launch", action="store_true",
                        help="Deploy but don't launch games")
    parser.add_argument("--wait", type=int, default=10,
                        help="Seconds to wait after launch (default: 10)")
    parser.add_argument("--game", help="Test only this game (by name)")
    parser.add_argument("--log-only", action="store_true",
                        help="Only check existing logs, don't deploy or launch")
    parser.add_argument("--deploy-first", action="store_true",
                        help="Run deploy_game.py before testing each game")
    parser.add_argument("--json", help="Output results to JSON file")
    args = parser.parse_args()

    games = KNOWN_GAMES
    if args.game:
        matched = {k: v for k, v in games.items()
                   if args.game.lower() in k.lower()}
        if not matched:
            print(f"[-] No game matching '{args.game}'")
            sys.exit(1)
        games = matched

    print(f"[*] Testing {len(games)} games...")
    if args.dry_run:
        print("[*] DRY RUN - no changes will be made")

    results = []
    for name, info in games.items():
        if args.log_only:
            game_dir = find_game_dir(name)
            r = {
                "name": name,
                "appid": info["appid"],
                "arch": info["arch"],
                "mode": info["mode"],
                "installed": game_dir is not None,
                "deployed": False,
                "launched": False,
                "log": check_log(game_dir) if game_dir else {},
                "status": "not installed",
            }
            if game_dir:
                r["path"] = str(game_dir)
                log = r["log"]
                if log.get("crash"):
                    r["status"] = "CRASH"
                elif log.get("init_complete"):
                    hooks = log.get('hooks', '?')
                    extra = ""
                    if log.get("goldberg"):
                        cb = log.get("callback_hooks", 0)
                        extra += f", Goldberg/{cb}cb"
                    if log.get("auth_failure"):
                        extra += f", {log['auth_failure']}"
                    r["status"] = f"OK ({hooks} hooks{extra})"
                elif log.get("found"):
                    r["status"] = "log found (no init)"
                else:
                    r["status"] = "no log"
            results.append(r)
        else:
            print(f"\n[*] Testing: {name} ({info['appid']})...")
            r = run_test(name, info, args)
            results.append(r)
            print(f"    -> {r['status']}")

    print_results(results)

    if args.json:
        with open(args.json, "w") as f:
            json.dump(results, f, indent=2, default=str)
        print(f"\n[+] Results written to {args.json}")


if __name__ == "__main__":
    main()
