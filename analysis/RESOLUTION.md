# 1024×768 내부 해상도 구현 — 2026-11-14

## 대상과 설계

지원 원본 SHA256: `1b70b78e8ec040697fced744cbc5f0d2a7ff3477cce35fce3185200f031ceabf`.

`compat/hd.json`이 배포 레시피다. `analysis/hd-preview.json`은 지형 버퍼 확장 전 실패한 초기 조사 자료로 실행에 사용하지 않는다. 패치 적용 시 원본 해시, 각 hunk 원본 바이트, 최종 해시를 모두 검사한다. 기존 EXE는 보존하고 새 EXE를 만든다.

| 경로 | 구현 |
| --- | --- |
| 화면 모드 | 004DEC88은 메뉴 모드 2 유지. 0046AFD0 전투 초기화에서 기존 엔진의 표면 해제→모드 4→표면 재생성 순서 사용. 초기 메뉴/결과 전환은 엔진의 기존 모드 2 복귀 경로 사용 |
| 렌더러 | 0115E2F8: +4/+8 화면 1024/768, +C 8bpp, +10/+14 현재 표면 pitch/높이. 0041C685 보조 표면 높이 768 |
| 전장 | 00CA1060..6C = (0,0,895,767). 지도 전체 보기 복귀 경로도 동일 rect/표면 크기 복원 |
| 지형 메모리 | 기존 00CFA788의 512×480 배열은 다음 전역과 붙어 있어 확장 금지. 새 PE .hd 섹션 VA 011D0000, virtual size 1MB. 지형 011E0000에서 896×768 사용 |
| 캐시 | 0047FE3E 바인딩, 0046BDBF 복사 시 버퍼/폭/높이 모두 변경. 0047FE99에서 원본의 고정 512 pitch 증분 스크롤 복사를 건너뛰고 00480553 전체 clear/redraw 사용 |
| 타일 | 화면 중심 전후 13타일 순회를 24로 확장. 지도 경계 검사는 유지. 5개 타일 렌더러의 dirty flag reader만 새 섹션의 1024바이트 all-ones 마스크로 연결. 기존 dirty mask 쓰기 경로는 전체 redraw 분기로 실행되지 않음 |
| 안개 | 0047FA10..0047FE3E의 표시용 shading/dirty cache, 00480850..00480C30의 overlay 순회도 24로 확장. 실제 탐험/유닛 시야 반경은 변경하지 않음 |
| HUD | 0043AB60 공통 초기 좌표를 X+384,Y+288. 초상화/명령 버튼/목록의 그리기와 hit test가 같은 좌표 데이터를 사용 |
| HUD 그림 | 원래 640×480 이미지의 source pitch는 유지. 0046C500 합성 시 원본 640폭을 화면 (384,288)에 배치. 투명 영역을 통해 넓은 전장이 보임 |
| 입력 | 00468140 HUD 배경 픽셀 hit test에 X-384 역변환. 월드/선택 좌표는 확장 rect를 사용하는 기존 투영 유지. cnc-ddraw adjmouse=true |
| 미니맵 | 0049DE70에서 공유 원점을 (851,673)으로 설정. 배경 표면에 그리는 동안에만 X를 원본 값으로 되돌린 후 복원. 카메라 footprint는 폭 7/4,높이 8/5 배율. 기존 map-world projection 유지 |
| 보조 표시 | 낮/밤 다이얼 X+384,Y+288, 하단 자원 표시줄/툴팁 Y+288. 화면 모드 재생성 시 기존 자원 표시줄 표면을 재사용해 내용 손실 방지 |
| 호환성 | 0048C580 설치 경로를 상대 경로로 반환. 0044FEA0 구형 영상은 기존 실패 fallback으로 생략 |

새 섹션에만 hook/immutable mask/지형 버퍼를 둔다. 기존 코드와 데이터를 일괄 치환하지 않는다. 난수 함수를 추가 호출하지 않으며 시뮬레이션 업데이트 주기를 변경하지 않는다. 전체 캐시 redraw는 단순하고 경계 검증이 쉬우나 저사양 성능 최적화 여지가 있다.

## 재현

개발용 Python 의존성: pefile, capstone, keystone-engine, unicorn. 배포 런처에는 Python이 필요 없다.

```text
python scripts/generate_hd.py --source PATH/TO/MMyth.exe --output compat/hd.json --exe PATH/TO/TEST/MMyth.HD.exe
python tests/test_hd.py PATH/TO/MMyth.exe
python tests/test_native.py
```

`generate_hd.py`는 고정 원본 해시를 확인하고 PE 헤더 여백/섹션 경계를 검사한다. 원본 파일을 배포하지 않고 패치 데이터만 생성한다. 게임 실행용 EXE 출력은 명시적으로 --exe를 지정해야 한다.

## 확인 범위와 남은 장기 검증

- 런타임 ReadProcessMemory: 모드 4, 화면 1024×768×8, 지형 표면 896×768, world rect (0,0,895,767).
- 메뉴 복귀: 모드 2, 화면 640×480×8 확인.
- 백제 첫 전투: 단일 선택, 드래그 다중 선택, 확장된 우측 영역에 우클릭 이동, 미니맵 카메라 이동, Escape 메뉴와 초기 메뉴 복귀. 시험 복사본의 빈 슬롯에 저장하고 불러온 뒤 미니맵/전장 조작 확인. 미탐험 영역으로 카메라 이동 시 확장 영역까지 안개 유지 확인.
- x86 실행 검사: 실제 지형 복사 함수의 896 source stride→1024 destination pitch, HUD 128열 유지와 앞뒤 sentinel, 공통 HUD 좌표, 미니맵 원점, 배경 hit test 역변환.
- C# 원본/패치 해시 검증 및 변조 거부, 업데이트 패키지 설치/백업/사용자 파일 보존/손상 거부/파일 잠금 발생 시 rollback.

전체 종족/시나리오, 지도 끝에서의 모든 건물·마법, 장시간 전투, 멀티플레이 동기화, 모든 DPI 및 전체 화면 환경은 아직 포괄 검증하지 않았다. 화면에 더 많은 지형이 보이는 것과 유닛 탐험 반경 확대는 별개다. 전투 팝업은 원본 크기/위치를 유지한다.


## 0.3.0 · 16:9 및 중앙 HUD

- `--wide`는 1280×720, 전장 1152×720, HUD 이동량 (+640,+240)을 생성한다. 모드 4의 실제 엔진 크기(004AEFDC/004AEFE3)도 변경한다.
- 0048B87C에서 자원 아이콘 3개, 숫자 4개, 구분자와 간격의 실제 너비를 계산한다. 첫 아이콘(0048B896)과 숫자 시작점(0048B8B9)이 같은 중앙 원점을 사용한다.
- 00431687의 하단 설명은 현재 선택된 폰트의 GetTextExtentPoint32A 너비로 중앙 정렬한다. TextOutA 인자와 호출 스택을 유지한다.
- 1024×768에도 같은 중앙 정렬을 적용한다. 640×480/단순 확대 모드는 기존 배치를 유지한다.
- 실제 16:9 런타임: 화면/pitch 1280×720, world rect (0,0,1151,719). 백제 첫 전투의 자원 중앙 정렬, 드래그 선택, 확장 영역 우클릭 이동, 미니맵 이동 및 명령 툴팁 위치를 확인했다.
- 두 내부 해상도 모두 실제 x86 코드 실행으로 버퍼 경계, HUD 좌표, 미니맵, 자릿수별 중앙 정렬과 GDI 설명 텍스트 인자를 검사했다.

```text
python scripts/generate_hd.py --wide --source PATH/TO/MMyth.exe --output compat/wide.json
python tests/test_hd.py PATH/TO/MMyth.exe MODULE_DIR wide
```


## 0.3.1 · 오른쪽 HUD 세로 중앙 배치

HUD의 480px 높이 배경을 y=(H-480)/2에 배치한다. 720p에서는 y=120으로 이전 y=240보다 120px 위에 위치한다. 공통 버튼/목록/초상화 좌표와 낮밤 표시, 미니맵 원점을 같은 DY로 변경한다. 화면 하단 자원 막대와 설명 텍스트는 화면 하단 기준을 유지한다.

- 0046C546: 배경 BltFast의 y 인자를 새 DY로 설정한다.
- 0046C247: 미니맵을 배경 표면에 그릴 때만 x를 DX만큼 빼고 y를 UP만큼 더한다. 기존 그리기의 H-480 역변환을 상쇄한 뒤 공유 원점을 복구한다.
- 00468140: 배경 투명 픽셀 hit test의 x와 y를 모두 역변환한다.
- 0049D900: 변경된 공유 원점을 사용하는 실제 미니맵 클릭 함수를 실행하여 지도 좌표 변환과 이전 위치 거부를 검사한다.
- 0048B870~0048BAD8: 자원 렌더러 전체를 원본 바이트로 복원한다.


## 0.3.2 · 위치 변경 롤백

중앙 배치 변경을 취소한다. 오른쪽 HUD는 DX=W-640, DY=H-480으로 화면 오른쪽 아래에 고정하고, 미니맵 배경 그리기 및 투명 픽셀 판정의 추가 y 보정을 제거한다. 자원 렌더러는 원본을 유지하고 하단 설명의 중앙 정렬 후크도 제거하여 원래 x=50으로 복원한다. 16:9 화면/전장 버퍼와 해상도에 필요한 오른쪽·하단 기준 보정은 유지한다.


## 0.3.4 · 하단 빨간 막대 보정

0048B810의 DirectDraw BltFast 호출에서 y는 H-12로 보정됐으나 x=6이 남아 있었다. 0048B866의 push/call을 후크하여 x=DX+6으로 전달한다. 원본 막대 길이와 값 계산은 유지한다. 실제 함수를 x86 에뮬레이터에서 실행하여 표면, x/y, 플래그와 호출 스택을 검증한다.


## 0.4.0 · 자원 정렬 / 일꾼 상태 / 전체 선택

`scripts/game_features.py`가 원본 해시로 검증된 주소에만 후크를 설치한다. 심볼은 레시피 `Features`에 기록한다.

- 자원 렌더러 0048B870의 아이콘/글리프 폭과 4개 수치를 합산하여 우측 4px 여백을 유지한다.
- 유닛 배열 007CA6E8, stride 2308, 1..1199. 등록 테이블 00A79620, HP +9C, 소유자 +76, 표시/탑승 +324, 분류 플래그 +1D8. 이동 유닛 bit1, 전투 bit4, 건물 bit2, 영웅 bit20000. 일꾼은 이동 유닛 중 전투·건물 제외.
- 휴식 판정: 현재 행동 +290=1, 대기 명령 +388=1, 예약 수 +3A0=0, +61C=0, 이동 플래그 +74=0 및 현재/목표 타일 일치. 다른 플레이어·죽음·숨김 제외.
- 전투 입력 0046DFF0에서 VK_BE/VK_C0/VK_TAB의 상승 에지를 처리한다. 기존 키 배열 0078C928 사용. 채팅 00B9022C, 원본 상태/조합키 가드 적용.
- native selection은 20개를 유지한다. 전체 그룹의 세대 포함 핸들을 별도 1200-entry 배열에 저장하고 추가 유닛의 선택 표시를 켠다. 수동 선택/해제에서 확장 그룹을 정리한다. 매 프레임 소유권·생존·세대·탑승 상태를 검증하고 앞쪽 native 슬롯을 보충한다.
- 그룹 명령 호출 지점 0046ED15에서만 00435040을 감싸 20개씩 원본 패킷을 생성한다. 시스템/글로벌 명령이나 개별 유닛 명령은 복제하지 않는다.
- 원본 송신 대기열은 5개 제한이다. 0042C490 앞에 추가 FIFO(256 packets)를 두고 여유가 생길 때 원본 큐로 전달한다. 원본 패킷 구조와 시뮬레이션을 변경하지 않는다. 전투 초기화에서 핸들/대기열 상태를 버린다.
- 0046C332 뒤에 원본 한국어 폰트로 `쉬는 일꾼 : N`을 그린다. 기존 툴팁 상태는 변경하지 않는다.
- `tests/test_features.py`에서 분류/입력/표시/정리/세대 검사와 실제 원본 명령 생성기를 실행하며 1,199개 유닛의 모든 핸들이 순서대로 전달됨을 검증한다.
- 이번 실제 화면 자동 검증은 사용자 Escape 중단으로 수행하지 못했다. 멀티플레이, 모든 특수 마법과 장시간 대규모 전투는 별도 검증 대상이다.

## 0.4.1 · 휴식 판정 회귀 수정

실제 실행 중 생성 직후 일꾼(type 31/20)의 현재 행동 +290=1, 현재 타일 +2A8=(22,100)/(26,100)인데 목표 +2B4는 0인 것을 확인했다. 목표 좌표 일치는 휴식의 불변 조건이 아니므로 해당 검사를 제거한다. 현재 행동·대기 명령·예약·이동 플래그 검사와 생존/소유권/표시 검사는 유지한다.

비전투 이동 유닛 전체라는 간접 분류 대신 +75의 일꾼 타입 4/7/20/21/23/31을 명시한다. 일반/황소 일꾼 6종에 대해 목표가 0 또는 과거 좌표일 때 포함되고, 작업/이동 명령·적 소유일 때 제외되는 실제 x86 코드 실행 회귀 검사를 추가했다. 선택 함수에 6종을 함께 넣어 모두 선택되는지도 검사한다.


## HUD 세로 중앙 · 빨간 막대와 테두리 하단 중앙 (0.7.5 이후, 800×600/1024×768/1280×720)

0.3.1 의 세로 중앙 배치를 다시 쓴다 (0.3.2 에서 되돌렸던 까닭: 배경 맨 아래 빨간 막대 띠(x 0..519, y 460..479)가 화면 가운데에 떠 보임).
이번에는 그 띠를 HUD 와 떼어 화면 맨 아래 가운데에 그린다. 배경 파일은 원래 `fnt\pannel.spr` 그대로다.

- DX=W-640, DY=(H-480)/2, UP=H-480-DY, FX=(W-520)/2, FY=H-19. 공통 버튼·목록·초상화 좌표(0043AB60), 미니맵 원점, 낮밤 표시는 DY 를 따른다.
- 0046C546: 배경 BltFast 한 번을 세 번으로 — 원본 (0,0,640,460)→(DX,DY), (520,460,640,480)→(DX+520,DY+460),
  막대 테두리 (0,461,520,480)→(FX,FY). y=460 줄의 왼쪽 520칸은 그리지 않는다. 결과값은 실패한 호출의 것을 돌려준다 (원본의 표면 잃음 복구 그대로).
- 0046C247: 미니맵을 배경 표면에 그릴 때 y 에 UP 을 더한다 (원래 코드가 H-480 을 뺀다).
- 00468140 (배경 투명 픽셀 판정, 원본 좌표 x, y-(H-480) 을 읽음): 테두리 자리(FX..FX+519, FY..H-1)는 x-FX·y 그대로 → 원본 461..479 줄.
  그 밖은 x-DX·y+UP. HUD 에서 그리지 않은 띠(원본 x<520, 460..479)는 HUD 가 아님(0).
- 0048B866: 빨간 막대(510×12)는 테두리 안 원래 자리 (FX+6, H-12) = 테두리 (+6, +7).
- 640×480(portable)은 바꾸지 않는다. 이전 실행본은 `replay-{hd,wide,svga}-0.7.5.json` 으로 남겨 그때 기록한 리플레이를 재생한다.
- 시험: `tests/test_hd.py` (세 번의 Blt 좌표·영역, 막대 좌표, 미니맵 클릭, 투명 판정 세 경우).

## Victory / defeat banner and the campaign stage map (engine, 2026-12-15)

`native/menu_fixes.h`, installed for recording and playback; both are optional (an unexpected executable keeps the native behaviour) and neither touches the simulation.

- **Banner.** States `0x18`/`0x1A` load `yfnt\winlogo.spr` / `loselogo.spr` and their `T*logo` shade (`448580`); `448750` draws each frame with `4B2430(0,0,w,h,frame)` (`4487EC`) and `4B0F50(0,0,w,h,frame)` (`44881F`). On a battle screen larger than the sprite the banner sat at the top left. The two calls go to wrappers that pass `((W-w)/2,(H-h)/2)` from `115E2FC`/`115E300`. Neither blitter clips, so the offset is 0 unless the screen is larger than the sprite.
- **Stage map** (state `0x0F`, `41B3D0`). One wide picture scrolled by `4E6608` (entry positions `0/-640/-1280/-1920`, `41B33F..`). The arrows (`4E9730`, `4E7208`) and the 5-pixel screen-edge strips (`4E64C0`, `4E6568`) add or subtract one from the speed `4E9AF8` per frame while held, it decays by one per frame afterwards, and `41B6E9` calls `41BA80(speed)` (move, clamp to `[W-width,0]`, return 1 at an end). Distance is therefore quadratic in the number of frames held: nothing ties it to the clock, so today a normal press overshoots the second chapter (the Goguryeo missions could not be reached). `stageScroll` replaces that call: a press moves one chapter (640 px in 300 ms by `GetTickCount`), holding repeats after 600 ms, and it returns 1 so the game keeps its own speed at zero. `41BA80` still performs the move, the clamp and the scroll sound.

`tests/test_menu_fixes.py EXE...` checks the sites on the original and every recipe build and runs the scroll logic at 20–1000 frames per second and four screen widths. **Not verified in the running game.**
