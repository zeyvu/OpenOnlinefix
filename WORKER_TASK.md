# Worker Task Brief — Round 7

## Context
Round 6 complete. Coordinator diagnosed two critical server-side auth failures:

1. **R.E.P.O** — Photon PUN `CustomAuthenticationFailed`. Game uses Facepunch.Steamworks for lobbies AND Photon PUN for game networking. Photon's `CustomAuthenticationType.Steam` sends a Goldberg ticket to Photon servers → rejected.

2. **Phasmophobia** — Unity Cloud auth blocks online. The winhttp.dll proxy skeleton exists (`build_unity_auth_proxy.py`) but needs testing.

Games confirmed working with Goldberg auto-detection (6 callback hooks each):
- Lethal Company, The Forest, Core Keeper, Terraria (x86), Overcooked 2 (x86)

## RULES
- Do NOT modify `build_onlinefix.py` or `gui.py` — coordinator owns those
- Do NOT modify `README.md` — coordinator owns it
- Always read a file before editing it
- Commit each task separately with prefix `R7-Task N:`
- Push all commits at the end

## Tasks

### Task 1: Build Photon Auth Bypass for R.E.P.O
Create `build_photon_auth_bypass.py` — intercepts Photon's Steam custom authentication.

**Analysis from coordinator:**
- R.E.P.O managed DLLs: `C:\Games\repo\steamapps\common\REPO\REPO_Data\Managed\`
- Photon DLLs: `PhotonRealtime.dll`, `PhotonUnityNetworking.dll`, `Photon3Unity3D.dll`
- Auth flow: `PhotonNetwork.ConnectUsingSettings` → sets `AuthValues` with `AuthType=Steam` → sends Goldberg ticket → server rejects
- Key types in PhotonRealtime.dll: `CustomAuthenticationType` enum (None, Custom, Steam), `AuthValues` class, `OnCustomAuthenticationFailed`
- Game uses Unity Mono (`MonoBleedingEdge/EmbedRuntime/mono-2.0-bdwgc.dll`)

**Approach:** Use Mono internal API from native code to hook managed methods at runtime. Load mono runtime functions (`mono_class_from_name`, `mono_method_desc_search_in_class`, `mono_compile_method`) from the game's mono DLL, find the `AuthValues.set_AuthType` setter, and patch it to force `None` instead of `Steam`.

Document the approach in `docs/PHOTON_AUTH_BYPASS.md`.

### Task 2: Test Unity Auth Proxy on Phasmophobia
Deploy the winhttp.dll from `build_unity_auth_proxy.py` to Phasmophobia (`C:\Games\phasmophobia\steamapps\common\Phasmophobia\`).

1. Build winhttp.dll proxy
2. Back up existing winhttp.dll if any
3. Deploy to Phasmophobia
4. Launch game briefly (10s) and check `unity_auth_proxy.log`
5. Report what requests were intercepted
6. Append results to `docs/UNITY_AUTH_BYPASS.md`

### Task 3: Create Mono Interop Header
Create `mono_interop.h` — reusable C header for hooking managed methods from native code.

Functions:
- `mono_find_class(assembly, namespace, class_name)` — find a Mono class
- `mono_find_method(klass, method_name, param_count)` — find a method
- `mono_hook_method(method, replacement)` — JIT hook via trampoline
- `mono_get_field_value(obj, field_name)` — read managed field

Document in `docs/MONO_INTEROP.md`.

### Task 4: Improve test_all_games.py
1. Add Goldberg detection to log parsing ("Goldberg steam_api detected")
2. Add callback hook count parsing ("X callback hooks installed")
3. Add auth failure detection ("CustomAuthenticationFailed", "PERMISSION_DENIED")
4. Add `--deploy-first` flag (runs deploy_game.py before testing)
5. Update `docs/GAME_RESULTS.md` with latest status

### Task 5: Document Third-Party Auth Patterns
Create `docs/THIRD_PARTY_AUTH_PATTERNS.md` covering all auth patterns:
1. **Photon PUN Steam Auth** — R.E.P.O (CustomAuthenticationFailed)
2. **Unity Cloud Auth** — Phasmophobia (PERMISSION_DENIED)
3. **PlayFab Auth** — Core Keeper (untested)
4. **EOS Auth** — Bodycam, Bread & Fred, Ravenswatch, RV There Yet
5. **EAC** — Bodycam
6. **Facepunch.Steamworks** — Lethal Company (works, no server validation)
7. **GDK / Xbox Live** — PEAK

### Task 6: Push to GitHub
Commit all tasks and push. Update `WORKER_STATUS.md` with Round 7 results.
