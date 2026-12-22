# Templates

## steam_settings/

Goldberg Steam Emulator configuration templates. Deploy these alongside Goldberg's
`steam_api64.dll` (or `steam_api.dll` for x86 games).

### Files

- `steam_appid.txt` — Set to 480 (Spacewar) for OnlineFix. Goldberg reads this for the emulated AppID.
- `account_name.txt` — Display name in emulated Steam. Default: "OnlineFix_User".
- `language.txt` — Game language. Default: "english".
- `configs.app.ini` — App-level config: build_id, DLC list, paths.
- `configs.user.ini` — User-level config: saves path.

### Per-Game Notes

No reference patches include steam_settings/ — the original OnlineFix (7-13 MB) handles
Goldberg configuration internally. Our lightweight approach requires these files for
games that need Goldberg-specific settings.

Games that may need custom steam_settings:
- **Ravenswatch**: Already has steam_settings/ with AppID 2071280 (we created it in R3)
- **Games with DLC**: Add DLC AppIDs to `configs.app.ini` under `[app::dlcs]`
- **Games with cloud saves**: Set `local_save_path` in `configs.user.ini`
