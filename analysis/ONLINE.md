# Online play on the community server (0.7.5)

All parts are applied by the injected engine (`native/online.h`, `native/mmp2p.c`) in the running process. Nothing in the executable on disk changes, so replay patch hashes and cross-version multiplayer are unaffected. Record and HUD modes only; each part verifies the bytes it replaces and is skipped on a mismatch. The launcher passes the server through `MYTH_HQNET_HOST/IP/PORT` and `MYTH_RELAY_SERVER/PORT` (`Core.OnlineHost`, `settings.json` `CommunityServer=false` turns everything off).

## Lobby address

`인터넷 대전` connects to `hqteam.hqteam.net:6112`. Strings: lobby name `4E1DF8` (20 bytes), fallback IPs `4E1E0C` and `4E1EBC` (16), chat name `4E1ECC` (16, too short for the domain, so the `push` at `49F9B9` is pointed at the lobby name). Ports: `push 6112` before `htons` at `49E435` (lobby) and `49F218` (chat). The server listens on 6114 because 6112 is taken on the same host. Server: `japanoxx-afk/rts-arena-launcher`, `deploy/mmyth-live/app/mmyth_nas_server.py` (HQnet lobby, results, relay).

## Input boxes

`4A4D40` creates a Win32 `Edit` child (no border, the game's font from object `+24`) and `4A4EA0` calls `MoveWindow` for it every frame (`4A4EC0`) with game coordinates. With cnc-ddraw: (1) the game window has no `WS_CLIPCHILDREN`, so every presented frame covers the box; (2) cnc-ddraw scales the picture but ignores `Edit` children except one (its Age of Empires II special case), so boxes sat at unscaled positions. The hook replaces that call: real client size from `GetWindowInfo` (cnc-ddraw swaps `GetClientRect`, even through `GetProcAddress`, once it switches to hook mode 3 for executables importing ddraw.dll), game resolution from the game's own `GetSystemMetrics` import, letterbox/integer scaling from `ddraw.ini` (`maintas`, `boxing`), a scaled copy of the font, `SetWindowPos`. `WS_CLIPCHILDREN` is set through user32's export table because cnc-ddraw's `SetWindowLong` replacement ignores style changes of the game window. At scale 1 the native `MoveWindow` runs unchanged.

## DirectPlay relay

Observed from dpwsockx's Winsock calls: every player listens on TCP 2300+ and binds UDP 2350+; session search goes to host:47624 (UDP and TCP, handed to the host's game by dplaysvr.exe), the host answers by connecting to the joiner's TCP port; guaranteed messages use one outgoing TCP connection per direction and peer; unguaranteed ones go UDP to UDP. So every participant needs incoming connections. `mmp2p.c` is started the first time the game itself creates a DirectPlay object (the three `CoCreateInstance(CLSID_DirectPlay)` call sites `4B3CFA`/`4B3DF1`/`4B43DC` are wrapped — loading dpwsockx.dll earlier would raise Windows' DirectPlay prompt for people who never play online, and cnc-ddraw rewrites the import slot itself). It replaces nine Winsock imports of dpwsockx.dll and routes them through the server (TCP+UDP 6116): players get a virtual address `10.207.x.y`, DirectPlay only ever learns those. A search for an address where no relay user is connected (`ENUMR … 0`: same LAN, VPN, older launcher) is sent directly as before; if the server is unreachable nothing is changed. Protocol and tests (real DirectPlay, one host and two joiners) are in the rts-arena-launcher repository (`arena_games/mmyth_p2p`, workflow `mmyth-p2p`).

Verified here: x86 fixture tests for the address patch, call-site replacement, viewport arithmetic and export lookup. The input boxes were seen working in a patched executable using the same logic (boxes visible; scaling fix not yet confirmed on screen). The relay passed the DirectPlay test program but **has not been confirmed with two real game clients**.

## Command delay (2026-12-06)

Multiplayer is lockstep with 50 ms turns (`4DEC84`). When the host starts the game (`43CE1D`) it takes the worst average ping of the room (`4858B0`: the pong handler `485970` keeps a running average per player, capped at 1000 ms), turns it into milliseconds with `(max(100, ping) / 100 + 1) * 100`, stores it at `79C660` and sends it to everybody in message `0x101` (`[+8] = ms`, at least 50). Every player, the host included, then waits `ms / 50 + 1` turns, clamped to 4..15 (`486580` → `7A0F40`, and `7A0F44` = turns / 3).

The `max(100, …)` floor (`mov edx,0x64` at `4858B1`) makes every game below 100 ms ping use 200 ms → 5 turns, i.e. a quarter of a second between a click and the units moving, although the clamp already guarantees 4. Observed on the relay: ping ≈ 20–45 ms, message `0x101` carrying 200, the joiner's turn N answered by the host's turn N about 196 ms later.

The engine sets the floor to 0 (`onlineTurnDelay`): below 100 ms ping the host sends 100 → 4 turns (200 ms); at 100 ms and above nothing changes. Emulated on the V1.070KR code: ping 10–99 → 200 ms / 5 turns before, 100 ms / 4 turns after; 100–199 → 5 turns both; 250 → 7 both. Only the host's value is used and the clamp is unchanged, so a host with this engine and joiners without it (or the other way round) still agree on the number of turns. Going below 4 turns would need the clamp changed in every copy and is not done.

## Command button hotkeys (2026-12-06)

Battle command buttons are 16-byte entries at `7A12C0`, filled once by `420AC0` with `420A50(type, icon, flag, KEY, key, &label, 0)` (`+6` virtual key, `+7` lower case, `+8` label pointer). A key press goes through the input queue (`78C2E8`) to `7CA360` and `4234E5` compares it with `+6` of the button in each panel slot. Labels come from text.dat through the pointer table at `CA1B3C` (8 bytes per label, label 12000 + 100 × index).

`native/button_keys.h` changes 사수 (hold position, label 13700, entry 22 at `7A1420`, filled at `420CEE`) from O to H, in the table and in the pushes that fill it, each only if it still holds O. Keys are local: commands, not keys, go over the network and into replays. Note that 격려 설정 (entry 43) also uses H; a unit showing both buttons reaches only the first one by key.


## Korean IDs

`004AE6E0` validates the sign-up/login ID and password (callers at 004AC372 and friends, message
"숫자, 영문만을 이용하여 아이디를 만들수 있습니다"). It accepts ASCII letters/digits and has a full EUC-KR branch
(Hangul lead bytes accepted, Hanja `CA..FD` and the `AD`/`AE` symbol rows rejected), but its first test
`004AE6EE test al,0x80 / jne 004AE75F` rejected every high byte before that branch. `onlineKoreanNames`
(online.h) replaces those 4 bytes with NOPs when community networking is installed. The server keeps names
as EUC-KR in a 20-byte field.

## HUD right-click cancel (native/hud_cancel.h)

Right-clicking a unit/research button queues the button command with the right-button bit
(`423970`..`423A38`: `A6EF82`=command, `A6EF84|=4`, `A6EF80`=0); `46ECDE` sends it with flag 1, and the
production branch `461784` (`[order+0x38C]==1`) removes one reservation of that type from the building's
list (`+0x41C`, 12-byte entries, count `+0xF0`, max 20) through `439590` and refunds it.

- The recipe rally hook at `46CCF0` runs after the HUD buttons in the same frame and replaced that command
  with a rally order. `rallyGate` keeps the rally only when nothing is pending or the pending command is
  the cursor default (`A6EF84==8`).
- `439590` removes the first matching reservation (the one in production). `cancelLatest` replaces the call
  at `4617CA` and removes the last one, so waiting reservations are cancelled before the one in production.
  This is a simulation rule: every player needs the same engine.

## Score board after leaving

- The in-game menu's quit button (`41E268`, menu state `0x17`) queues command `0x55` (`435040`) and
  sets the countdown `B2EB78 = 20`; when it runs out `46C6C7` calls `472F20` (menu result 8 at `472A35`
  calls it too). Online (`F6F3D8 == 1`) that function wrote the result (`B8DD2C`/`B90068`) and went
  straight to the post-game lobby screen `0x140`: a player who left never saw the score board.
- Victory (`0x18`→`0x19`, `448530` returns `0x1C`) and defeat (`0x1A`→`0x1B`, `448560`) reach the
  board through state `0x1C` (`472770`: display mode, `4397E0`) and `0x1D` (`4727D0`: `42C630`,
  board `439CC0`, then the online result and `0x140`). With `A6EF5C != 1` that result is the same as
  `472F20`'s (too short / dropped `CED8E8` / observer race 6 → `3`, otherwise defeat `2` and the
  score), except that `4727D0` also counts tick 1500 itself as too short. The offline branch of
  `472E90` already quits this way (`A6EF5C = 0`, next `0x1C`).
- `onlineScoreboard` (online.h) replaces the online branch at `472F33` with the same route:
  `A6EF5C = 0`, `CECC38 = 0x1C`, state `0x8C`, `46C8B0`. Local screens only.
  Test: `tests/test_leave_scoreboard.py EXE` (original and every recipe executable).

## Player colours in the game room (2026-12-24)

`native/team_colors.h`; `tests/test_team_colors.py [--room yfnt\titlelobby.spr] EXE...` checks every address below on the original and the resolution builds, the dot ellipse against the real room picture, and runs the colour rules on the host.

**How a colour is drawn.** Sprites use palette indices 237..239 for the owner's colour. Every draw goes through a 256-byte table per owner slot at `4D893C + slot*256`, the identity except for those three indices: slot 0 blue (237), 1 red (234), 2 orange (219), 3 purple (222), 4 cyan (225), 5 yellow (228), 6 green (231), 7 white (216). Start-up (`4724C0` → `41C120`) derives, once, nine brightness levels at `64CD00 + (slot*9 + level)*256` (`41BD40`) and two highlight tables at `4E9B00` / `4EA300` (`41BE30`, `41BEC0`). The minimap dot comes from eight immediates in `4172E0` (`EF EB 87 E0 E3 E6 E9 FB`). The simulation reads none of it. The engine keeps a copy of the three entries of every table as start-up built them and, for slot *s* with colour *c*, writes the entries of slot *c* into slot *s* — no palette search, exact for every brightness level.

**The room** (state 5, `43B280` enter / `43B6A0` step, also used to set up a single-player battle when word `[4DECC0]` ≠ 0). Background `yfnt\titlelobby.spr` has a column "색" with one dot per slot at (176, 41 + 24·row) in the fixed order above; names are at (26, 32 + 24·row), the ready marks at x 298. Slot rows are 6 bytes at `79C5D0` (`+0` nation: 0 empty, 6 closed; `+5` alliance), DirectPlay ids at `79C5B0[slot]`, own slot `[CBDC3C]`. The step returns −1 while the room stays, 1 on start, 2 on back (`43C4A0` gets the same value). Mouse: `D375B0` x, `D375B4` y, `D375B8` button.

- The background draw (`4B0D30` at `43B8EE`, back surface locked: bits `[115F80C]`, pitch `[115E308]`) is wrapped; afterwards the dot of the colour a slot holds is copied over that slot's dot (an ellipse inside the wooden ring, which is the same picture in every row).
- A click on a dot (own slot; the host or a single player also the computer slots) takes the next colour that no other player in the room holds. The table stays a permutation: the empty slot that held the colour gets the old one.

**Everybody sees the same.** The host owns the table. An unknown message type ends in the game's message box (`487D02` → `4AFD00`), so nothing new can be sent to a game without this code. The table travels in the game's own ping instead (type `0x108`, `{0x108, clock [B60CF8], 4, slot}`, 16 bytes; the host pings once a second in the room, `43C8C2`): 12 more bytes `{"MCL1", kind, slot, colour, 0, colours[8]}`.

| | sender | receiver without this code |
|---|---|---|
| kind 1, to all | host: on every change (guaranteed) and once a second | a player answers with a normal pong (`485A00` → `486E30`); the clock is the host's, so the host gets one more valid sample |
| kind 2, to the host only | a player who clicked | the host ignores pings (`485A00`) |

A request is never broadcast: other players would answer it with pongs carrying the requester's clock and the host would average those into its ping (`485970`, which decides the command delay). The host takes the slot from the sender's DirectPlay id, not from the message. A player learns the host's id from the sender of a kind-1 ping, so with a host that lacks this code the dots cannot be clicked and everybody keeps the fixed colours. The receiver `487CD0` is wrapped at both call sites (`4B5109` DirectPlay, `48695E`) and always runs afterwards.

**When it applies.** Entering the room resets to the fixed order; "back" resets again; "start" keeps the table for the battle, and the first pass of the main loop outside a battle after it (states 3, 22, 23, 0x18, 0x1A, 0x1C, 0x1D count as the battle) restores the fixed order, so a campaign or a loaded game never shows the colours of the last room.

**Limits.** A player whose game lacks this code (older launcher) sees the fixed colours. Replays are drawn with the fixed colours (the choice is not recorded yet). **Not verified in the running game**: the dots, the click and two real clients.
