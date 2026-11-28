# 천년의신화 중계 서버 NAS 배포

삼국지천명2 서버(samchun-live)·RTS ARENA 를 올린 것과 같은 방식이다. File Station + Portainer 만 쓴다.

## 1. File Station (https://akansas.synology.me:5001/)

1. `game-servers` 안에 `1000year-relay` → 그 안에 `app`, `data` 폴더를 만든다.
2. `1000year-relay/app/` 에 이 저장소의 `server/relay.py` 를 올린다.
3. `1000year-relay/` 에 `deploy/relay/compose.yaml` 을 올린다 (보관용).

## 2. Portainer (https://akansas.synology.me:9443/)

1. 게임 서버 Docker 환경(rakmu-server, samchun-server 가 보이는 곳)을 고른다.
2. 다른 스택이 **30614, 30615** 를 쓰지 않는지 확인한다.
3. Stacks → Add stack → 이름 `1000year-relay` → Web editor 에 `compose.yaml` 내용을 붙여 넣는다.
4. Environment variables: `RELAY_PUBLIC_IP` = NAS 공유기의 공인 IP (기본값 112.159.73.235).
5. Deploy → 컨테이너 `1000year-relay` 가 healthy 가 되는지 본다.

## 3. 확인

- VM 안에서: `http://<VM>:30615/healthz` → `{"ok": true, "players": 0, ...}`
- 바깥에서: 런처로 게임을 켜면 세션 폴더(`%LOCALAPPDATA%\1000year\R\<세션>`)의 `relay-log.txt` 첫 줄 근처에
  `relay connected as <내 공인 IP>` 가 찍힌다.

## 4. 업데이트

`app/relay.py` 를 새 파일로 바꾸고 Portainer 에서 컨테이너를 재시작한다. 진행 중인 대전은 끊기므로
아무도 게임 중이 아닐 때 한다.
