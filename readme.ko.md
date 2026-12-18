# Streamlink Recorder

컨테이너 하나에서 여러 방송을 녹화합니다. 작업, 대시보드에서 작성한 인증 스크립트, MP4 변환 대기열은 `/config/recorder.sqlite3`에 저장됩니다.

## 실행

```bash
mkdir -p config
docker run -d --name recorder --restart unless-stopped --stop-timeout 35 \
  -p 8080:8080 \
  -v "$PWD/config:/config" \
  -v /mnt/extHDD/streamlink/videos:/data \
  -e TZ=Asia/Seoul \
  ghcr.io/drowsy-probius/streamlink-recorder:latest
```

컨테이너는 `0.0.0.0:8080`에서 대시보드를 엽니다. 대시보드 인증은 없습니다. UID/GID 1000이 `/config`와 `/data`에 쓸 수 있어야 합니다.

## 인증 스크립트

대시보드의 **인증 스크립트**에서 Python 또는 Bash 코드와 스크립트에 전달할 값을 JSON으로 등록합니다. 앱은 등록값을 환경 변수로 전달하고, 스크립트는 HTTP 헤더 JSON을 표준 출력으로 반환해야 합니다.

```python
import json
import os

print(json.dumps({"Cookie": os.environ["CHZZK_COOKIE"]}))
```

값 입력 예시:

```json
{"CHZZK_COOKIE":"NID_AUT=...; NID_SES=..."}
```

외부 비밀 저장소를 사용하려면 조회 코드를 스크립트 본문에 작성하고 주소·토큰·필드명 등을 값 JSON에 넣습니다. 앱에는 OpenBao 전용 설정이나 전용 네트워크가 없습니다. [OpenBao 코드는 참고 예시](examples/openbao_headers.py)일 뿐 자동으로 설치되거나 선택되지 않습니다.

스크립트는 방송 확인과 녹화 연결 때마다 실행됩니다. 테스트 결과와 로그에는 헤더 이름만 표시합니다. 스크립트 타임아웃은 `PROVIDER_TIMEOUT`(기본 12초)입니다.

## 작업별 HTTP 프록시

녹화 작업의 **HTTP 프록시**에 http://proxy1:8888 같은 주소를 입력하면 그 작업의 Streamlink 방송 확인과 다운로드에만 적용됩니다. 비워 두면 직접 연결합니다. 저장 후 작업 행의 **프록시 테스트**를 누르면 컨테이너가 저장된 프록시로 curl --proxy <주소> https://ifconfig.co/json을 호출하고 확인된 IP와 위치를 표시합니다. 프록시 컨테이너 이름을 사용하려면 recorder와 프록시가 같은 Docker 네트워크에 있어야 합니다. 인증 스크립트와 FFmpeg에는 이 설정을 강제로 적용하지 않습니다.

## MP4 변환

기본 인코더는 CPU `libx264`입니다. 변환과 ffprobe 검증에 성공하면 같은 위치에 같은 파일명의 `.mp4`를 게시한 뒤 원본 TS를 삭제합니다. **원본 TS 보존**을 체크하면 둘 다 남습니다. 실패·중단·이름 충돌 때는 TS를 유지합니다.

GPU 설정은 앱이 추측하지 않습니다. 하드웨어 인코더를 쓸 때만 사용자가 선택한 장치를 Compose의 `devices`에 연결하고, 작업 편집 화면의 **하드웨어 장치 경로**에 컨테이너 안 경로를 입력합니다. 장치가 필요 없는 CPU/NVENC 작업은 이 입력을 비워 둡니다.

## 주요 환경 변수

SQLite 스키마는 SQLAlchemy 모델과 Alembic revision으로 관리합니다. 컨테이너가 시작될 때 보류 중인 revision을 자동으로 `head`까지 적용하므로 이미지 업데이트 때 DB 파일을 수동으로 다시 만들 필요가 없습니다. DB 파일은 업그레이드 전에 별도로 백업하는 것을 권장합니다.

| 변수 | 기본값 | 의미 |
|---|---|---|
| `PORT` | `8080` | 대시보드 포트 |
| `DB_PATH` | `/config/recorder.sqlite3` | SQLite 경로 |
| `DATA_DIR` | `/data` | 녹화 루트 |
| `CHECK_INTERVAL` | `15` | 방송 확인 주기(초) |
| `FFMPEG_SEGMENT_SIZE` | `690` | TS 분할 길이(분), 0이면 분할 안 함 |
| `FILEPATH_TEMPLATE` | 앱 기본값 | 저장 경로 템플릿 |
| `DISCORD_WEBHOOK` | 없음 | 시작·종료 알림 |

## 개발

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
```

GitHub Actions는 매주 Streamlink 최신 버전을 확인합니다. 코드 push와 수동 실행은 항상 빌드하고, 주간 실행은 현재 고정 버전이 최신이면 빌드하지 않습니다. 이미지 게시가 성공한 뒤에만 `pyproject.toml`과 `uv.lock`을 갱신합니다. 중간 아티팩트는 업로드하지 않으며 저장소 아티팩트와 GHCR 이전 이미지 수를 제한합니다.
