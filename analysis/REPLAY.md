# V1.070KR replay adapter

Reference projects inspected: 태조왕건 `native/engine.cpp`, `src/engine.py`, `src/replay_store.py`; 삼국지천명2 `src/ReplayEngine.cs`, `tools/replay_engine.py`, `tools/replay_archive.py`, `tools/add_replay_initial_save_probe.py`. Their addresses and executable hashes were not reused.

## Native boundaries

- `46C5A0`: battle attempt, before and after state. Calls which change no checked state and consume no commands are omitted.
- `4353A1`: a received packet has passed native timestamp eligibility; capture the 104-byte packet and the actual player queue index. This includes slots 0–7, not only local UI input.
- `435356`: playback replaces all eight consumed-command queues. Full generation handles and native per-player order are preserved. Offline timestamp latency is normalized to one tick.
- `46C69C`, `46C6A9`: preserve recorded dispatch availability and wall-clock gate outcomes. Playback pacing is separate from deterministic outcomes.
- `48D330`/`48D6F0`: native initial save/full load. `48D170` redirects only the adapter's private operation to a session file. User save slots are not overwritten. Preserve the save notification queue around checkpoint creation.
- `470CD1`: bootstrap from initialized menu state 9 or 220, use full loader and native battle graphics entry `46AFD0`, then enter battle state 3. Seal on leaving the battle.
- `435040`: suppress live player commands during playback. Recognize the original entry or the existing verified HD mass-selection trampoline before patching it.

State diagnostics: native tick, RNG seed, unit count, FNV-1a over stable unit identity/type/owner/HP/current+pending orders/position/rally coordinates, and all eight players' resources/population fields. This is a diagnostic checksum, not exhaustive equality. Before/after mismatches stop playback; the adapter does not overwrite RNG to conceal a mismatch.

## File and lifecycle

`MYTHRP01` trace: magic, then tag 1 + 40-byte before/after/result/count header + count × (player uint32 + packet[104]); final uint32 FFFFFFFF. Maximum 400 commands per attempt, 50 per slot, 20 selected handles per packet. Trace cap 128 MiB.

`.mythreplay`: `MYTHPK01`, three length-prefixed data records: bounded JSON identity, native checkpoint (up to 32 MiB), sealed trace (up to 128 MiB). SHA-256 of payloads, original game, patched executable, embedded engine; strict field sizes, command/player/handle limits and frame continuity; no executables in archives. Atomic publication only after a second full validation. Session files are retained on failure.

The launcher embeds the x86 DLL and extracts it to a content-addressed cache, then attaches before a battle. Native hook installation validates the baseline and rolls back edits if installation fails. A separate `--replay-watch` process seals/publishes the archive even if the launcher closes first. Replay monitor mode does not take the launcher singleton mutex.

## Verification performed 2026-11-15

1. Actual captured match: 26 consumed commands (movement, harvest, rally, production), 797 retained frames, ticks 0–771. Native full restore and every recorded before/after state passed. Initial unfiltered attempt recording exposed idle timer calls, then an independent playback exposed the wall-clock gate; both were fixed and retested.
2. Extended state check including resources: a test-only engine build starts from a native checkpoint and submits one native diplomacy packet for each of slots 0–7. Captured 8 packets, 1,081 retained frames, ticks 0–1,080. The production engine (without the fixture injector) replayed all frames to COMPLETE without mismatch.
3. A second live playback of that trace passed pause (no tick change), single-step (exactly one tick), resume, 8× speed and COMPLETE at tick 1,080. Menu autoload required no manual match setup.
4. C++ x86 fixture tests execute the actual capture/injection/checksum/parser functions: eight slots, 50-packet boundary, invalid slot/overflow rejection, generation handle retention, truncated input rejection. C# archive tests cover all eight slots, round trip, exact extraction, missing seal, invalid player/selection count, modified payload, extra bytes and oversized metadata.

Not verified: two separate PCs connected in a real network match, disconnect/rejoin, long-running multiplayer, or every campaign script. Multiplayer support is an experimental implementation; the eight-slot integration test is not a claim of two-PC network verification. No broad game balance or existing resolution patches are changed.

## Observer correction 0.6.6

Terrain visibility alone does not expose cached hidden units. `4069B0` checks unit `+1C` before drawing, then suppresses repeated draws using `+60`. Around `46BE00`, active registry entries with positive HP and in-world byte `+324 == 1` temporarily receive visible=1 and previous-tick draw stamp; both fields are restored before simulation resumes. This includes enemy units without exposing embarked/dead units.

`433560` is the shared positional sound queue, not just UI notifications. Its previous unconditional return muted combat effects. A native entry filter now suppresses only events with both map coordinates zero and forwards positional effects to the unmodified queue. Portrait renderers remain suppressed.

Resource text is composed in a top-down 32-bit DIB and committed with one BitBlt/ReleaseDC, after background/unit/selection stages and before final presentation. Non-antialiased Korean font avoids repeated blended glyph accumulation and 8-bit palette dithering. Tests verify complete/stable repeated panel commits and preservation of unrelated terrain pixels.

Actual 6,880-frame, tick 6,507 recording replayed to COMPLETE with state agreement: diagnostic counters recorded P1 13,595 and P2 48,553 successful unit draws, 4,785 positional sound queue forwards. Sound routing was verified in the executable; physical speaker output was not independently measured. The deterministic snapshot remains a diagnostic subset, not exhaustive memory equality. An optional session `diagnostics.enabled` file enables per-second `observer-diagnostics.txt` counts.

## Observer correction 0.6.8

The 0.6.6 unit draw counters were insufficient proof of visible sprites: the native renderer could stamp a unit as drawn while its local-player fog tint still hid its pixels. The revised adapter wraps both native map-unit draw calls (`480C84`, `480DBA`), resolves the current sprite and draws it with its owner's daylight palette. It preserves map depth order and supplements active units missing from local display lists. Renderer-only visibility now includes derived fog words at `AAF4A6` (160 × 160 × 2 bytes); originals are restored before simulation. The separate ground-unit traversal (`480C9C`, `480CAD`, `480CC5`, `480CC9`) expands from radius 13 to 24 like the HD terrain traversal.

Extra observer sprite draws must use clipped native variants `46A330`/`46A3D0`. An extended replay exposed the un-clipped path writing outside the target at a screen edge; it was replaced. `tests/test_replay_render.py` executes both actual clipped blitters with synthetic pixels and palette, checks all four edges, fully outside positions and the center, and verifies guard bytes and exact normal/mirrored output. Run with Python, the original executable and an optional directory containing pefile/unicorn.

`115E308` is the pixel pitch of the last locked surface, not a stable screen width. Resource positioning now uses configured width `115E2FC`. GDI only rasterizes a non-antialiased 430×148 text mask offscreen. The mask is written as white/black palette indices into the final native 8-bit frame before presentation, and its clean underlay is restored afterward. This avoids per-stage GDI conversion, changes of temporary surface width, and accumulating old digits.

`native/build-replay.cmd observer-test` builds the identical renderer with test-only camera setup for the retained 120×120 two-player fixture. It requests the enemy starting location (100,18), validates complete resource masks, and exports native pre-presentation frames 60/200/400 with the actual DirectDraw palette. Production builds do not reposition the camera or write these diagnostic files. Actual UI and full-resolution native frames showed red enemy workers/hero/buildings where the earlier build displayed only terrain or remembered foundations. Test outputs are local and are not part of release packages.

Final clipped-blitter integration completed all 6,880 recorded frames through tick 6,507 without a diagnostic state mismatch. Actual frame exports 60/200/400 retained the same 406 white header pixels (mask SHA-256 prefix `735d95fb275b8857`) while resources, buildings and workers changed. The observed in-game window and full-resolution exports showed enemy red workers, a soldier/hero and buildings. Production package embedding and a short installed replay are also checked before deployment. This remains a two-player local recording test, not a two-PC multiplayer certification.

## Observer audio and match clock 0.6.9

The queue filter alone could not restore enemy effects: native harvest and combat code calls `42BC80` before enqueueing sounds and skips them when the local player has not explored the event tile. Thirty-one verified audio-only call sites now bypass that local fog test during playback, with a camera-distance check before queue admission. `tests/test_replay_audio.py` traverses every affected branch in the original x86 executable, rejects gameplay memory writes or other calls and checks balanced sound arguments. This includes the shared-tail harvest branch at `45FE7D` as well as `45FEAF`.

The native queue consumer retains positional audio and its distance expands to the wide viewport. A hook at the native effect-wave call verifies `4B8800` requests reach `4B8710`'s playing state. The actual retained 6,880-frame replay completed with unchanged diagnostic states: 1,878 formerly hidden local-vision audio events admitted, 2,672 effect-wave calls, and 2,672 buffers reporting playing. This verifies game audio routing and buffer playback; physical speaker output was not separately recorded.

Hero arrival creates effect kind 29 at `401E98` and positional sound 21 at `401E7C`. Playback now skips the kind-29 draw entry at `4905D0`, while preserving effect allocation, updates and game RNG, and suppresses its chime at the queue filter. The x86 fixture checks that kind 29 is suppressed while other kinds pass through and that positional combat sounds remain enabled.

The upper match clock uses `A6EA50 × nominal tick milliseconds`, matches replay duration and pauses with simulation. Replay speed only changes how quickly the same game time advances. It uses the same clean indexed-surface composition as the resource table, with a separate restored underlay. Normal launch without replay recording injects `hud` mode: only the final presentation call is wrapped, with no command capture, world reveal, AI hooks or watcher process. A normal-game HUD fixture rendered the clock (00:10) with ordinary restricted vision and no command recording file. `hud-test` only automates the test checkpoint load and frame export; production HUD mode starts normally through the game's menus.

## Observer selection, minimap and names 0.7.5

Three observer gaps had the same cause: local-player state that the earlier corrections only overrode while map sprites were drawn.

- **Clicking enemy units.** The unit under the cursor comes from `46D590` (called once, at `46E3E0`; result stored in `CED858`). It returns nothing for a tile whose local fog byte (`A7D4A6`) is 2 and skips units whose local visibility byte `+1C` is 0 (`463680`). The call is now wrapped with the same temporary fog/visibility override used for drawing (`ObserverView` + `ObserverUnits`), restored before the simulation continues. The site is patched only when it still holds the original call, so an unexpected executable keeps the native rule instead of refusing to play.
- **Minimap dots.** The minimap is redrawn inside the selection/HUD stage (`46BEA0` → `46C460` → terrain `49D7C0`, units `49DA70`). `49DA70` plots a unit only when `463330` returns 1, which reads dword `+20`. The placement update (`4182D7`–`418372`) sets that flag from the local team's fog and the unit's per-team seen byte, so enemy dots vanished outside the recorder's vision (smaller at night). `ObserverDots` sets `+20` for live, in-world units during that stage and restores it afterwards. `463330` has no other caller.
- **Player names.** The 8 × 15-byte name table at `7A0D38` is not part of a save: the loader (`48DA02`) writes the "computer" label into every slot and then the local profile name into slot 0. A recording now stores the table as `names.bin`; the archive keeps it as `PlayerNames` in the JSON identity and playback writes it back after the restore. Recordings without names label several human players by slot (player byte `+2`: 0 human, 1 computer).

The replay list reads map, size, players and factions from the initial save itself (`ReplayArchive.Describe`), so it also works for earlier recordings: map block at file offset `46` (name `+8`, width/height `+8C/+8E`); the state block `A6E9A8` (`C034C` bytes) is located from the end of the file (`13C` + `168` bytes and one `904`-byte record per live unit follow it) and validated by the eight player slot/bit bytes at `B137BC + n × 33D4`. Factions are named from each player's starting worker type (23/7, 20/31, 4/21), which also resolves a random pick.

Verified: x86 fixture tests for the dot flag and name table; archive tests for names and a synthetic save; the parser against three retained recordings (two skirmish, one two-human match). **Not verified in the running game**: clicking and minimap behaviour rest on the disassembly above.

## Every player's hero announcements in playback

Producing a hero (`45E860`, type flag `+B60D34 & 8`) and losing one (`40E546`) show the announcement panel `453280` on object `78D028`: portrait, name and a voice line picked by `4916C0` (read-only lookup in the message table `D43EF8`). Both paths first compare the unit owner `+76` with the local player `CBDC3C` (`45E8ED jne`, `40E559 jne`), so a replay only showed the recorder's heroes. The loss path also marks the alert location (`42C5E0`). In a live match these run on one PC only, so they cannot feed the simulation; the RNG draw before the production check (`45E88A`) is outside the skipped code and unchanged.

Playback removes both branches when the original bytes are present (an unexpected executable keeps the native rule). `tests/test_hero_notice.py ORIGINAL_EXE` checks the skipped code builds only stack arguments and calls `4916C0`/`453280`/`42C5E0`, and that the 133 functions they reach never write `A6EA5C` or `A6EA60`. **Not verified in the running game.**

## Hero bar below the announcement

The announcement is drawn in the selection stage `46BEA0` (`46C353` asks `452AB0` on `78D028` whether one is active, `46C368` draws it with `4532B0`). The local hero portrait bar (`drawHeroes`, local_ui.h) was painted in the last stage (`observerHud`, before `46C380`), so it covered the announcement's portrait at the top left. `installHeroLayer` now replaces the call at `46C353` with `heroLayer`, which paints the bar and then calls `452AB0` (no stack arguments). `46BEA0` has a single path to that site (the recipes' stubs at `46C247`/`46C332` jump back before it). The underlay is still restored after presentation. `tests/test_hero_layer.py EXE`.

**Lowest layer (2026-12-15).** Before the portrait was still not low enough: the bar covered the chat lines. `46BEA0` finishes the unit markers, unlocks the surface (`46C196`) and calls `466520` on `B9022C` at `46C1A1`, which writes the chat and message lines through GDI (`GetDC` on the surface, `[ecx+0x44]`); the panel, the chat input (`49DB80`) and the arrival portrait come after it. `heroLayer` now replaces the call at `46C1A1` instead of `46C353` (paint the bar, then `466520`), so the bar is under all of them. The first lock failing (`46BEB7`) jumps to `46C19C`, still before the site. `tests/test_hero_layer.py EXE...` (original and every recipe build). **Not verified in the running game.**

## Selected-unit panel for every owner (2026-12-29)

With one unit selected (`A7957C == 1`, handles at `A79580`) the selection stage calls `424760` at `46C303`, which draws the unit's panel with `407A70` (its only caller is `424799`). `407A70` draws the common parts for any unit, but three parts first compare the owner `+76` with the local player `CBDC3C` and return for anyone else:

- `407D30` (`407D6C jne 408039`): what a building is making. For state `+290` = 0x0F (unit), 0x32 (research) or 0x0B (upgrade) it finds the matching button in the table `7A12C0`, draws its icon at `B8D6F6/B8D6F8`, the gauge from `+74` and the name through GDI.
- `408340` (`40836C jne 4084A5`): the 3-per-row icons of the units a building or transport carries (`40C380` count, handles at `+6AA`).
- `407AF0` (`407B01 jne 407BF7`): the animated part of building types 0x4A and 0x10 (per-race art of the owner, which stays in `EDX`).

A replay therefore showed production and research only in the recorder's buildings (the local player type 6 already bypasses the first two checks). In playback the three branches are replaced by NOPs, only when the bytes are the original ones. The routines read the unit and draw; a live match runs them on one PC only. `tests/test_replay_panel.py EXE` checks the bytes, that the three routines are reached from the panel only and that none of the 75 functions they reach writes the RNG. Not verified in the running game.

## One recording per battle (2026-12-29)

Until now a game process recorded once: `finish()` set `completed`, `advanceHook` then passed every later tick straight through, and the second and later battles of the same launch (the normal case in the internet lobby) had no replay. The launcher reported nothing, so players saw "the replay is sometimes not saved". Other ways a match ends without a replay: the engine stops with `ERROR: ...` in `status.txt`, or the game is killed during the battle (`RECORDING n tick` stays, `commands.partial` has no end record).

Now `finish()` in recording mode only clears the per-recording state (`frames`, `frame`, `commands`); the first tick of the next battle calls `begin()`, which calls `nextRecording()`: it makes `<session>-<n>` (n = 2, 3, ...) next to the launcher's session folder, copies `identity.json` there with `RecordedAt` set to the current UTC time, points the private save path (`checkpoint`) at its `initial.dat` and switches `recordRoot` - the folder for `commands.partial`, `names.bin`, `timing.txt` and `status.txt`. Everything else (control, music status, relay log) stays in the launcher's folder. Without `identity.json` (launcher not recording) or when the folder cannot be made, recording stops as before. Test builds keep the single recording.

Both launchers publish every finished session under `R\` (`Replays.Recover`), so the C# launcher picks the extra folders up at its next start; the RTS-Arena launcher also publishes them while the game runs. Not verified in the running game.
