# Worker Task R27 — Test untested games

## DO NOT MODIFY: gui.py, README.md

## Goal
Patch and test the games below that haven't been personally tested by the user yet.
For each game: deploy the patch, launch, check if the game reaches main menu,
check if you can navigate to multiplayer/online, and report what happens.

## Games to test (NOT tested by user yet)

These are the only games to work on. Do NOT touch games already verified by user.

1. **Bread and Fred** (1607680) — hook, Unity x86, EOS proxy needed
2. **Cuphead** (268910) — hook, Custom engine, local+online co-op
3. **Deep Rock Galactic** (548430) — hook, UE4, pure Steam
4. **Hearts of Iron 4** (394360) — proxy, Clausewitz engine
5. **Human Fall Flat** (477160) — hook, Unity x86, needs DisableGPAHook=1
6. **Noita** (881100) — hook, Custom engine x86, needs DisableGPAHook=1
7. **Phasmophobia** (739630) — hook, Unity IL2CPP, Photon+Vivox
8. **Ravenswatch** (2071280) — hook, Custom engine, EOS proxy
9. **Risk of Rain 2** (632360) — hook, Unity Mono, EOS+PlayFab
10. **RV There Yet** (3949040) — hook, UE5, EOS (RedpointEOS)
11. **Satisfactory** (526870) — hook, UE5, EOS SDK

## For each game, report:
- Does the game reach the main menu? (yes/no)
- Can you navigate to multiplayer/online section? (yes/no)
- Can you create a lobby or start hosting? (yes/no)
- Any errors in the log? (paste relevant lines)
- Does the relay connect? (check OnlineFix.log for relay messages)

## Games ALREADY TESTED BY USER — DO NOT TOUCH:
- MP confirmed: Lethal Company, Moon Sweepers, Stardew Valley, Gamble With Friends, Necesse
- Lobby works: Teardown, The Forest, Valheim, R.E.P.O, Project Zomboid, Terraria, Stick Fight
- Network issues: Golf With Your Friends, Barotrauma, Factorio, Raft
- Broken: Castle Crashers, Core Keeper, Defilade, Dome Keeper, Moving Out 2, Overcooked 1, PlateUp
- Can't patch: Bodycam, Meccha Chameleon, Palworld, PEAK

## Output
Write results to `docs/R27_RESULTS.md` with a table of findings per game.
Commit with prefix "R27:"

## Rules
- Do NOT modify gui.py (coordinator-owned)
- Do NOT modify README.md (coordinator-owned)
- Do NOT add games beyond the ones listed
- Test one game at a time, kill after testing
