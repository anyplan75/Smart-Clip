# Smart-Clip — 에이전트 안내

## 포트

- 원본은 `/Users/anyplan/Dev/포트배정.md` 입니다.
- 이 앱 대역은 **43100–43199** 입니다. 여는 번호: 서버 43100, 화면 43130.
- 다른 앱 번호를 쓰지 않습니다.
- 3000·5173·8080·9000처럼 다른 회사 앱이 흔히 쓰는 번호와, 다른 우리 앱 번호는 쓰지 않습니다.

유튜브 재생목록·영상에서 핵심 구간을 골라 NAS에 저장하는 앱입니다.
작업 폴더: `/Users/anyplan/Dev/Smart-Clip`. GitHub: `anyplan75/Smart-Clip`.

## 먼저 읽을 것

- `작업인계.md`
- `작업일지.md` 맨 위 2~3개
- `전체구조안내서.md`는 필요한 절만

## 실행

로컬:

```bash
# 터미널 1
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. uvicorn app.main:app --host 0.0.0.0 --port 43100

# 터미널 2
cd frontend
npm install
npm run dev
```

화면: `http://127.0.0.1:43130`. Tailscale에서는 `http://juns-macmini:43130` 또는 맥의 `100.` 주소와 43130.

로그인 뒤 자동 시작: `scripts/install-login-start.sh`. 이미 켜진 서버는 끄지 않습니다.

Final Cut Pro 타임라인 검증용 DTD(새 맥·도커에서 한 번): `scripts/get-fcpxml-dtd.sh` → `data/fcpxml_dtd/`. 없으면 자동편집이 검증에서 실패합니다(시험도 실패).

아이폰·아이패드 앱:

```bash
npm install
npm run build:ios
```

앱 안의 서버 주소는 사용자가 Tailscale 이름이나 100.x 주소로 넣습니다. 폰에서 Tailscale을 켜야 맥 서버에 닿습니다. 아이폰·아이패드에서는 끌어다 놓기를 보여 주지 않습니다.

도커:

```bash
cp .env.example .env
# .env 에 GEMINI_API_KEY, NAS_HOST_PATH 를 넣습니다.
docker compose up --build
```

맥·아이폰·아이패드 사파리에서 같은 주소로 열고, 홈 화면에 추가하면 앱처럼 씁니다.

## 꼭 지킬 것

- 비밀 값은 코드에 넣지 않습니다. 이름은 `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `NAS_OUTPUT_PATH`, `NAS_HOST_PATH` 입니다.
- 분석·제미나이 질문 문구·저장 규칙은 `backend/` 에만 둡니다. `frontend/` 는 화면만 담당합니다.
- 자료 이름 앞에는 `[Smart-Clip]_` 를 붙입니다.
- `node_modules/`·`.next/`·`data/`·`.env` 는 커밋하지 않습니다.
- 전역 앱 보호·서버 분리·배포 보안은 `.cursor/rules/app-protection.mdc`(Grok Build Master Rules)를 절대 규칙으로 따른다.
- `GEMINI_API_KEY` 또는 NAS 경로가 없으면 가짜 성공을 보여 주지 말고 한국어 오류를 보여 줍니다.
- 2단계는 `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`도 필요합니다. 없으면 한국어 오류를 보여 줍니다.

## 작업 방식

- 시작: 이 파일 → `작업인계.md` → `작업일지.md` 맨 위.
- 코딩은 `/Users/anyplan/Dev/Smart-Clip`에서만 합니다.
- 구조가 바뀌면 `전체구조안내서.md`·인계·일지를 같이 고칩니다.

## 비밀 열쇠 위치와 제미나이 키 교체

- API 키는 맥미니 Dev 폴더의 `/Users/anyplan/Dev/.pass` 파일에 들어 있습니다.
- 키 값은 코드·문서·채팅·로그·깃허브에 적지 않습니다. 필요할 때만 그 파일에서 읽어 이 프로젝트의 비밀 파일(`.env`, `.env.local`, 비밀암호 파일 등)에 넣습니다.
- 기존 제미나이(Gemini) API 키가 바뀌었습니다. 이 프로젝트가 `GEMINI_API_KEY` 또는 제미나이를 쓰면, 예전 키를 그대로 두지 말고 `.pass`의 새 제미나이 키로 교체합니다.
- 클라우드 비밀 저장소(Firebase Secret 등)에 제미나이 키가 있으면 거기도 새 키로 바꿉니다.
