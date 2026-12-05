# Online play on the community server (0.7.5)

All three parts are applied by the injected engine (`native/online.h`, `native/mmp2p.c`) in the running process. Nothing in the executable on disk changes, so replay patch hashes and cross-version multiplayer are unaffected. Record and HUD modes only; each part verifies the bytes it replaces and is skipped on a mismatch. The launcher passes the server through `MYTH_HQNET_HOST/IP/PORT` and `MYTH_RELAY_SERVER/PORT` (`Core.OnlineHost`, `settings.json` `CommunityServer=false` turns everything off).

## Lobby address

`인터넷 대전` connects to `hqteam.hqteam.net:6112`. Strings: lobby name `4E1DF8` (20 bytes), fallback IPs `4E1E0C` and `4E1EBC` (16), chat name `4E1ECC` (16, too short for the domain, so the `push` at `49F9B9` is pointed at the lobby name). Ports: `push 6112` before `htons` at `49E435` (lobby) and `49F218` (chat). The server listens on 6114 because 6112 is taken on the same host. Server: `japanoxx-afk/rts-arena-launcher`, `deploy/mmyth-live/app/mmyth_nas_server.py` (HQnet lobby, results, relay).

## Input boxes

`4A4D40` creates a Win32 `Edit` child (no border, the game's font from object `+24`) and `4A4EA0` calls `MoveWindow` for it every frame (`4A4EC0`) with game coordinates. With cnc-ddraw: (1) the game window has no `WS_CLIPCHILDREN`, so every presented frame covers the box; (2) cnc-ddraw scales the picture but ignores `Edit` children except one (its Age of Empires II special case), so boxes sat at unscaled positions. The hook replaces that call: real client size from `GetWindowInfo` (cnc-ddraw swaps `GetClientRect`, even through `GetProcAddress`, once it switches to hook mode 3 for executables importing ddraw.dll), game resolution from the game's own `GetSystemMetrics` import, letterbox/integer scaling from `ddraw.ini` (`maintas`, `boxing`), a scaled copy of the font, `SetWindowPos`. `WS_CLIPCHILDREN` is set through user32's export table because cnc-ddraw's `SetWindowLong` replacement ignores style changes of the game window. At scale 1 the native `MoveWindow` runs unchanged.

## DirectPlay relay

Observed from dpwsockx's Winsock calls: every player listens on TCP 2300+ and binds UDP 2350+; session search goes to host:47624 (UDP and TCP, handed to the host's game by dplaysvr.exe), the host answers by connecting to the joiner's TCP port; guaranteed messages use one outgoing TCP connection per direction and peer; unguaranteed ones go UDP to UDP. So every participant needs incoming connections. `mmp2p.c` replaces nine Winsock imports of dpwsockx.dll and routes them through the server (TCP+UDP 6116): players get a virtual address `10.207.x.y`, DirectPlay only ever learns those. A search for an address where no relay user is connected (`ENUMR … 0`: same LAN, VPN, older launcher) is sent directly as before; if the server is unreachable nothing is changed. Protocol and tests (real DirectPlay, one host and two joiners) are in the rts-arena-launcher repository (`arena_games/mmyth_p2p`, workflow `mmyth-p2p`).

Verified here: x86 fixture tests for the address patch, call-site replacement, viewport arithmetic and export lookup. The input boxes were seen working in a patched executable using the same logic (boxes visible; scaling fix not yet confirmed on screen). The relay passed the DirectPlay test program but **has not been confirmed with two real game clients**.
