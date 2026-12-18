# Streamlink Recorder

컨테이너 하나에서 여러 방송을 동시에 녹화합니다. 작업과 스크립트 등록 정보, MP4 변환 대기열은 로컬 SQLite에 저장합니다. 대시보드에서 작업을 추가하고 녹화 시간, 파일 크기, 분할 수와 변환 진행률을 확인할 수 있습니다.

## 시작

UID/GID 1000이 `/config`와 `/data`에 쓸 수 있어야 합니다. 아래 예시는 현재 사용자가 UID 1000인 Linux 환경을 기준으로 합니다. 패키지가 비공개이면 `read:packages` 권한으로 먼저 `docker login ghcr.io`를 실행하세요.

```bash
mkdir -p config data providers
docker run -d --name recorder --restart unless-stopped --stop-timeout 35 \
  -p 127.0.0.1:8080:8080 \
  -v "$PWD/config:/config" -v "$PWD/data:/data" \
  -v "$PWD/providers:/providers:ro" \
  -e TZ=Asia/Seoul \
  ghcr.io/drowsy-probius/streamlink-recorder:latest
```

컨테이너 안에서는 `0.0.0.0:8080`에 바인딩합니다. 예시의 호스트 포트는 루프백입니다. LAN에서 직접 열려면 `-p 8080:8080`을 사용하세요. **대시보드와 API에는 인증이 없습니다.** 접속자는 작업을 변경하고 스크립트를 실행할 수 있습니다. 대상 도메인 제한이 없어 등록된 헤더를 다른 서버로 전송할 수도 있습니다. 신뢰하는 네트워크에서만 접근을 허용하세요.

1. [대시보드](http://127.0.0.1:8080)에서 필요하면 **인증 스크립트**를 등록합니다.
2. **녹화 작업**에서 방송 URL, 이름, 화질, 스크립트와 변환 설정을 선택합니다. 저장하면 방송 감시를 시작합니다.
3. 작업을 정지하거나 설정을 수정하면 현재 파일을 마무리합니다. 편집한 작업이 활성 상태라면 다시 연결합니다. 작업 삭제 시 생성된 녹화 파일은 그대로 남습니다. 이미 예약된 변환은 계속 실행됩니다.

기존 단일 채널용 환경 변수는 사용하지 않습니다. 저장소의 기존 Compose 예시는 이전 이미지용이며 이번 버전의 실행 예시는 위 명령입니다.

## 인증 스크립트와 OpenBao

기본 제공 스크립트는 [examples/openbao_headers.py](examples/openbao_headers.py)입니다. 아래 옵션을 이미지 이름 앞에 추가하고 **인증 스크립트 → 스크립트 등록 → OpenBao**를 선택하세요. 토큰 파일은 UID 1000에서 읽을 수 있어야 합니다. 토큰 교체를 반영할 수 있도록 토큰이 든 전용 디렉터리를 마운트합니다.

```bash
-v "$PWD/secrets:/run/secrets:ro" \
-e BAO_ADDR=https://bao.example.internal \
-e BAO_KV_MOUNT=secret -e BAO_KV_PATH=streaming/chzzk \
-e BAO_KV_FIELD=chzzk_cookie -e BAO_TOKEN_FILE=/run/secrets/bao_token
```

기본 KV v2 예시는 `secret/data/streaming/chzzk`에 대한 읽기 권한만 필요합니다. `chzzk_cookie` 필드는 `NID_AUT=...; NID_SES=...` 형태의 문자열입니다. 기본 헤더는 `Cookie`입니다. 필요하면 `BAO_HEADER`, `BAO_KV_VERSION=1`, `BAO_NAMESPACE`, `BAO_CACERT`를 지정합니다. 평문 HTTP는 `BAO_ALLOW_HTTP=1`일 때만 가능합니다.

범용 스크립트는 호스트의 `providers/`에 Python 파일, Bash 파일 또는 실행 파일로 둡니다. 등록 화면에서 이름을 붙이고 작업에 연결합니다. 다음은 로컬 파일을 읽는 Python 예시입니다.

```python
import json
from pathlib import Path

cookie = Path("/run/secrets/cookie").read_text().strip()
print(json.dumps({"Cookie": cookie}))
```

- stdout에는 헤더 이름과 문자열 값으로 구성된 JSON 객체 하나를 출력합니다. 종료 코드는 성공 시 0입니다. 테스트는 값 대신 헤더 이름만 표시합니다.
- 방송 조회와 녹화 시작 및 재연결마다 새 값을 가져옵니다. 이미 열린 녹화 연결은 유지합니다. OpenBao에 저장된 값의 갱신은 별도 발급 프로세스가 담당합니다.
- 스크립트 실패 시 인증 없이 녹화를 시도하지 않습니다. 다음 주기에 다시 조회합니다. 헤더는 파이프로 전달하며 SQLite에 저장하지 않습니다. URL과 작업 이름은 저장되므로 비밀값을 넣지 마세요.

## MP4와 하드웨어 가속

기본 설정은 H.264 CPU 인코딩과 AAC 오디오입니다. 분할된 각 TS를 녹화 종료 후 하나씩 변환합니다. 예를 들어 `방송 part1.ts`는 같은 폴더의 `방송 part1.mp4`가 됩니다.

- **원본 TS 보존**은 기본 해제입니다. FFmpeg가 정상 종료하고 ffprobe로 재생 시간 및 영상·음성 트랙 수를 확인한 후 MP4를 게시하고 TS를 삭제합니다. 체크하면 둘 다 남깁니다.
- 실패, 중단, 기존 MP4와 충돌하면 TS가 남습니다. 변환 오류는 설정을 조정한 뒤 **MP4 변환 → 재시도**로 처리합니다. 변환 도중 컨테이너가 종료되면 다음 시작 시 대기열로 돌아갑니다.
- **변환 안 함**은 TS를 유지합니다. **리먹스**는 재인코딩하지 않아 크기가 크게 줄지 않습니다. 변환 중에는 TS와 임시 MP4를 동시에 저장할 공간이 필요합니다.
- 출력 옵션은 `-preset veryfast -crf 23 -b:a 128k`처럼 입력합니다. 지원하는 옵션은 `-preset -crf -cq -qp -global_quality -b:v -maxrate -bufsize -b:a -ac -ar -r -g -profile:v -level:v -tune -threads -bf`입니다. 코덱과 입력·출력 경로는 앱이 관리합니다.

VA-API 또는 Intel QSV 사용 시 아래 인자를 추가합니다. 실제 하드웨어와 드라이버에서 선택한 인코더를 지원해야 합니다.

```bash
--device /dev/dri:/dev/dri \
--group-add "$(stat -c %g /dev/dri/renderD128)" \
-e DRI_DEVICE=/dev/dri/renderD128
```

`docker exec recorder vainfo --display drm --device /dev/dri/renderD128`으로 지원 프로필을 확인할 수 있습니다. NVIDIA NVENC를 사용하려면 NVIDIA Container Toolkit과 `--gpus all -e NVIDIA_DRIVER_CAPABILITIES=video,compute,utility`가 필요합니다.

## 설정

| 환경 변수 | 기본값 | 의미 |
|---|---|---|
| PORT | 8080 | 컨테이너 HTTP 포트 |
| DB_PATH | /config/recorder.sqlite3 | 로컬 DB 경로. 인스턴스 간 공유 금지 |
| DATA_DIR | /data | 녹화 경로 |
| PROVIDER_DIR | /providers | 신뢰하는 스크립트 디렉터리 |
| PROVIDER_TIMEOUT | 12 | 스크립트 타임아웃(초) |
| CHECK_INTERVAL | 15 | 방송 상태 확인 주기(초) |
| FFMPEG_SEGMENT_SIZE | 690 | 분할 길이(분). 0이면 분할하지 않음 |
| FILEPATH_TEMPLATE | [기본 템플릿](util/common.py) | 날짜 형식과 `{plugin} {author} {title} {id} {category} {stream}` 사용 |
| DISCORD_WEBHOOK | 없음 | 방송 시작·종료 알림 |

## 개발과 배포

Python 3.13, uv, FFmpeg/ffprobe, Docker가 필요합니다. 대시보드는 빌드 시 TypeScript로 컴파일합니다.

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
./build.sh
./test-run.sh
```

[Recorder image](.github/workflows/image.yml)는 매주 월요일 04:17 KST와 main 변경 때 uv로 최신 호환 안정판을 확인합니다. `pyproject.toml` 버전이 최신이면 이미지 빌드와 푸시를 생략합니다. GitHub의 **Run workflow**는 같은 버전도 빌드합니다. 새 버전일 때 모든 이미지 태그가 게시된 뒤에만 `pyproject.toml`과 `uv.lock`을 main에 커밋합니다. 실행 중인 컨테이너는 교체하지 않습니다.

### 저장 공간 관리

- 이 저장소의 Actions 아티팩트와 실행 로그의 기본 보존 기간은 7일입니다. 이 설정은 GitHub 저장소 설정에 적용하며 다른 저장소에는 적용하지 않습니다.
- 빌드 중간 파일을 아티팩트로 업로드하지 않고 setup-uv의 원격 캐시를 사용하지 않습니다. main 워크플로가 성공하면 저장소에 남아 있는 만료 전 아티팩트 중 최신 3개를 보존합니다.
- GHCR에서는 latest와 이전 자동 빌드 2개를 보존합니다. 같은 이미지에 붙은 여러 태그는 한 버전입니다. 별도 태그를 추가한 이미지와 태그가 없는 매니페스트는 정리 대상에서 제외합니다. latest가 없으면 이미지 삭제를 건너뜁니다.
- 삭제 예정 목록만 확인하려면 GitHub CLI로 로그인한 뒤 아래 명령을 실행합니다. 기본 실행에서는 삭제하지 않습니다.

~~~bash
python3 scripts/retention.py
~~~
