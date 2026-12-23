# Game Status Report

Updated: 2026-12-23

## Summary

- **Verified working**: 13 games (all on new proxy-mode-default build)
- **Needs investigation**: 2 games (Moon Sweepers, Terraria)
- **Build**: OnlineFix64.dll 251,904B (proxy-mode-default, safe GPA redirects)

## Verified Working (13 games)

All tested by user: game launches, Shift+Tab overlay works, can host/join.

| # | Game | Engine | Arch | Mode | MP Status |
|---|------|--------|------|------|-----------|
| 1 | Lethal Company | Unity Mono | x64 | Proxy | 2-player confirmed |
| 2 | Stardew Valley | .NET 6 | x64 | Proxy | 2-player confirmed |
| 3 | Gamble With Friends | Unity | x64 | Proxy | 2-player confirmed |
| 4 | Necesse | Java | x64 | Proxy | 2-player confirmed |
| 5 | Teardown | Custom | x64 | Proxy | Lobby works |
| 6 | The Forest | Unity Mono | x64 | Proxy | Lobby works |
| 7 | Valheim | Unity Mono | x64 | Proxy | Lobby works |
| 8 | R.E.P.O | Unity Mono | x64 | Proxy | Lobby works |
| 9 | Project Zomboid | Java | x64 | Proxy | Lobby works |
| 10 | Stick Fight | Unity | x64 | Proxy | Lobby works |
| 11 | Bread & Fred | Unity | x64 | Proxy | Lobby works |
| 12 | Cuphead | Unity | x64 | Proxy | Lobby works |
| 13 | Deep Rock Galactic | UE4 | x64 | Proxy | Lobby works |

## Needs Investigation (2 games)

| # | Game | Arch | Issue |
|---|------|------|-------|
| 14 | Moon Sweepers | x64 | New build crashes in hook mode, proxy mode fails ownership check. Works with legacy 250,368B hook-mode build only. |
| 15 | Terraria | x86 | Pure .NET exe (only imports mscoree.dll), winmm injection impossible. Proxy steam_api.dll loads but game window never appears. |

## Technical Notes

- All 13 working games use proxy mode (8 callback hooks + GPA redirects)
- Proxy mode detects real Valve steam_api by SizeOfImage and export count
- BIsSubscribed/BLoggedOn/GetAppID intercepted via GetProcAddress redirect (not inline hooks)
- Flat API inline hooks removed — they corrupt adjacent thunks (only 16 bytes between exports)
- Moon Sweepers needs inline hooks on BIsSubscribed because Steamworks.NET caches P/Invoke pointers before GPA redirect activates
- Terraria needs a different injection strategy — exe doesn't import any DLL we can proxy
