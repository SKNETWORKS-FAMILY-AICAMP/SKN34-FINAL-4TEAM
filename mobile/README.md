# STORYFORK 모바일 앱 (`mobile/`)

Android·iOS를 한 코드로 만드는 Expo(React Native, TypeScript) 앱입니다. 앱은 STORYFORK 웹을 전체 화면 WebView로 띄우고, 직접 하는 일은 **알림과 하단 탭**뿐입니다.
결정 배경은 [#943](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/943)입니다.

## 한눈에 보기

| 항목 | 내용 |
|---|---|
| 스택 | Expo SDK 58·React Native 0.88·React 19.3, TypeScript |
| 화면 | 웹 전체 화면 WebView + 앱이 그리는 하단 탭 5개. 로그인·가입·알림함·알림 설정·독서·집필은 모두 웹 화면 |
| 인증 | 웹 세션 그대로(HttpOnly `refresh_token` 쿠키를 WebView가 보관). 네이티브 로그인·API 클라이언트 없음 |
| 알림 | 웹이 브리지로 알린 새 알림을 로컬 알림으로 표시. Android는 FCM 원격 푸시도 받음(설정 시) |
| 호출 | 공개 `/api`는 웹 화면이 부름. 앱은 AI·DB를 직접 호출하지 않음([아키텍처](../docs/architecture.md)) |
| 식별자 | iOS `bundleIdentifier`·Android `package` `com.storyfork.app`, 링크 scheme `storyfork` |
| 배포 | 스토어 배포 없음. iOS 시뮬레이터용 `.app`을 [Mobile CD](#시뮬레이터용-빌드-받기-mobile-cd)가 릴리스 |

```mermaid
flowchart TB
  subgraph App["모바일 앱"]
    Shell["WebShell<br/>WebView·상태바 띠·오류 안내"]
    Tabs["TabBar<br/>홈·탐색·내 서재·알림·내 정보"]
    Bridge["bridge.ts<br/>zod 검증·기준선"]
    Local["expo-notifications<br/>로컬 알림"]
    Push["useAndroidPush<br/>FCM 토큰"]
  end
  Web["STORYFORK 웹<br/>EXPO_PUBLIC_API_BASE_URL"]
  Core["Core /api"]
  Shell --> Web
  Tabs -->|"웹 라우터 이동 스크립트"| Web
  Web -->|"postMessage"| Bridge
  Bridge --> Local
  Push -->|"storyfork.device"| Web
  Web -->|"/api/v1/me/push-devices"| Core
  Web -->|"SSE·알림 API"| Core
```

## 실행·설정

Node 22.13+·24.3+·26+(React Native 0.88의 `engines`)와 npm이 필요합니다. iOS는 macOS의 Xcode·CocoaPods, Android는 Android Studio(SDK·에뮬레이터)를 씁니다.

```bash
cd mobile
npm install
npx expo run:ios      # iOS 시뮬레이터에 개발 빌드를 설치·실행 (예: --device "iPhone 17 Pro")
npx expo run:android  # Android 에뮬레이터·기기에 개발 빌드를 설치·실행
npx tsc --noEmit      # 타입 검사
npm test              # 단위 테스트(node --test)
```

| 설정 | 의미 |
|---|---|
| `EXPO_PUBLIC_API_BASE_URL` | 앱이 여는 웹 주소(비밀 아님, 번들에 들어감). 없거나 비면 로컬 Compose web nginx `http://localhost:5173`. 바꾸면 `npx expo start --clear` |
| `MOBILE_GOOGLE_SERVICES_FILE` | 루트 `.env`. `com.storyfork.app`용 Firebase 설정 파일 경로. 있으면 `app.config.js`가 Android `googleServicesFile`로 넣고 원격 푸시(`extra.androidRemotePush`)를 켬. 바꾸면 개발 빌드를 다시 만듦 |
| Core `PUSH_SNS_ENABLED`·SNS FCM V1 플랫폼 ARN·발송 자격 | Android 원격 수신 검증에 필요([Core 설정](../backend/core-service/README.md#실행과-설정)) |
| Core `APP_CORS_ALLOWED_ORIGIN` | Vite를 거쳐 접속하는 개발 WebView의 출처 |

- `app.config.js`는 루트 `.env`가 있으면 읽습니다. `google-services.json`·`GoogleService-Info.plist`·`.env*`는 커밋하지 않습니다(설정은 루트 `.env` 하나).
- `ios/`·`android/`는 Expo가 `app.json`으로 생성하는 폴더라 커밋하지 않습니다(`.gitignore`). 네이티브 수정이 필요하면 `npx expo prebuild`로 꺼냅니다.
- `app.json`의 `plugins`에는 `expo-secure-store`(Face ID 권한 끔)만 있습니다. `expo-notifications` 플러그인은 APNs 권한(`aps-environment`)을 붙여 무료 개발자 계정으로 서명할 수 없게 되고 로컬 알림에 필요 없어 넣지 않았습니다. 넣을 때는 iOS 권한 영향을 확인합니다.

### 웹 주소 규칙

- 웹이 Web Locks(`navigator.locks`)로 로그인 갱신을 조율해 **보안 컨텍스트(https 또는 localhost)** 에서만 로그인됩니다.
- iOS 시뮬레이터는 호스트의 localhost가 그대로 통합니다. Android 에뮬레이터의 `http://10.0.2.2:5173`은 보안 컨텍스트가 아니라 `adb reverse tcp:5173 tcp:5173`으로 `http://localhost:5173`을 쓰거나 https 서버를 씁니다.
- localhost·로컬 네트워크가 아닌 서버는 https여야 합니다(iOS ATS, http는 Expo 템플릿 Info.plist의 `NSAllowsLocalNetworking`만 허용).
- 로컬 Vite 개발 서버로 확인하려면 그 주소를 이 변수로 주고, Core CORS 허용 origin과 맞춰야 POST가 통과합니다.

### 아이콘·스플래시

- 앱 아이콘은 웹 `frontend/public/favicon.svg`의 브랜드 마크(보라 `#6D4AE0` 바탕에 흰 `SF`, -6° 회전)로 만든 `assets/`의 PNG이고 `app.json`이 가리킵니다.
- `icon.png`는 iOS가 모서리를 깎으므로 끝까지 채운 알파 없는 1024px이고, Android 전경·모노크롬은 안전 영역 66% 안입니다.
- 아이콘을 바꾸면 `npx expo prebuild --platform ios --no-install`로 반영합니다. 이 명령은 `ios/`를 지우고 다시 만들어 `Pods`도 사라지므로 다음 `npx expo run:ios`가 `pod install`부터 전체를 다시 빌드합니다.
- 스플래시는 `expo-splash-screen` 플러그인을 쓰지 않아 설정이 없습니다(시작 화면은 흰색).

## 기능 구조

| 기능 | 동작 |
|---|---|
| WebView | 시작 주소는 웹 origin. safe area를 지키고 iOS는 뒤로·앞으로 스와이프, Android 하드웨어 뒤로 = WebView 뒤로(갈 곳이 없으면 앱 종료) |
| 링크 | 같은 origin만 앱 안에서 엶. 다른 origin의 http(s)·mailto·tel은 시스템 브라우저·메일·전화로, 그 밖의 scheme(javascript·file 등)은 열지 않음 |
| 로딩 실패 | 서버 꺼짐 등에는 빈 화면 대신 오류 안내와 `다시 시도` |
| 하단 탭 | 홈·탐색·내 서재·알림·내 정보 → 웹 `/`·`/search`·`/lib`·`/notifications`·`/me/profile`. 페이지를 새로 읽지 않고 웹 라우터로 이동해 주소 기록이 쌓이고, 현재 주소에 맞는 탭이 선택됨. 홈 표시줄 영역까지 채움 |
| 상태바 띠 | WebView 밖의 불투명한 띠를 웹 body 배경색으로 칠함(다크 테마·상태바 글자 색·하단 탭 색도 따라감). WebView는 그 아래에서 시작하고 위아래 바운스를 꺼 웹 상단 바가 상태바를 가리거나 끌려 내려오지 않음 |
| 로그인 유지 | 웹의 HttpOnly `refresh_token` 쿠키를 WebView(iOS는 WKWebView 기본 저장소)가 보관해 앱을 다시 켜도 웹이 세션을 복구 |
| 로컬 알림 | 웹이 알린 목록에서 기준선 이후 새로 생긴 읽지 않은 알림만 `expo-notifications`로 표시(foreground여도 배너) |
| 알림 탭 이동 | 로컬 알림·`xcrun simctl push` 알림을 누르면 웹 `noticeTarget`과 같은 규칙의 같은 origin 경로로 이동. 앱이 종료된 상태에서 눌러 시작해도 그 경로로 엶 |
| Android 푸시 | FCM 기기 토큰을 웹 세션으로 Core에 등록. SecureStore에는 Android 설치 UUID만 보관 |

웹 코드는 바꾸지 않습니다. 배경색은 앱이 주입한 스크립트가 읽어 보냅니다.

| 파일 | 역할 |
|---|---|
| `App.tsx` | 앱 진입·화면 연결 |
| `src/WebShell.tsx` | WebView·상태바 띠·오류 안내·뒤로가기·브리지 수신, 웹으로 앱 메시지 주입 |
| `src/device.ts` | 알림 권한·로컬 알림·Android 채널 |
| `src/useAndroidPush.ts` | Android 채널·권한·FCM 토큰 발급·설치 UUID(SecureStore) |
| `src/bridge.ts` | 웹 → 앱 메시지 검증(zod)과 알림 기준선 반영 |
| `src/arrivals.ts` | 로컬 알림을 띄울 새 알림 판정 |
| `src/webview.ts` | WebView 이동 판정(같은 origin·외부·차단), 알림을 눌렀을 때 갈 주소, 탭 이동 스크립트 |
| `src/tabs.ts` | 하단 탭 5개와 웹 경로, 현재 주소에서 선택할 탭 |
| `src/appearance.ts` | 웹 body 배경색 읽기(주입 스크립트·메시지 검증)와 상태바 띠·하단 탭 색 |
| `src/notification.ts` | 알림 타입·`noticeTarget`(웹과 같은 규칙)·알림 데이터에서 이동 경로·푸시 알림 ID |
| `src/config.ts` | 웹 주소(빈 값은 기본값)·웹 주소 만들기 |
| `src/TabBar.tsx`·`src/TabIcons.tsx` | 하단 탭 화면과 단색 선 아이콘(웹 `StrokeIcon`과 같은 24px·굵기 2) |
| `scripts/android-demo.mjs` | CI Android 시연 녹화 |
| `push-example.apns` | `simctl push` 예시 |

| 의존성 | 용도 |
|---|---|
| `react-native-webview` | 웹 화면 |
| `expo-notifications` | 로컬 알림·권한·FCM 기기 토큰 |
| `expo-secure-store`, `expo-crypto` | Android 설치 UUID 생성·보관 |
| `expo-constants` | `extra.androidRemotePush` 읽기 |
| `zod` | 브리지 메시지 검증 |
| `react-native-safe-area-context` | 노치·홈 인디케이터 여백(내장 `SafeAreaView`는 deprecated·iOS 전용) |
| `react-native-svg` | 하단 탭 선 아이콘(네이티브 모듈이라 추가 뒤 `npx expo run:ios`로 다시 빌드) |
| `@types/node`(개발) | `node:test` 타입(TypeScript 6은 `types` 기본값이 비어 있음) |

## 브리지 메시지

형식과 규칙의 정본은 [알림 계약](../docs/notification-event-contract.md#모바일-앱-webview-브리지-메시지)입니다. 웹은 앱 안에서만(`window.ReactNativeWebView`가 있을 때) 보내고, 앱은 SSE에 연결하거나 Core를 직접 부르지 않습니다.

| 방향 | type | 보내는 때·필드 |
|---|---|---|
| 웹 → 앱 | `storyfork.ready` | 웹이 앱 메시지 수신을 시작할 때. `account`(회원 ID, 비로그인 `null`). 받은 뒤에만 기기 등록·알림 탭 전달 |
| 웹 → 앱 | `storyfork.notifications` | 알림 목록 첫 쪽을 읽을 때마다. `userId`, `items[]`(`id`·`kind`·`targetType`·`targetId`·`targetEpisode`·`summary`·`read`·`createdAt`) |
| 웹 → 앱 | `storyfork.logout` | 로그아웃·계정 전환 |
| 주입 스크립트 → 앱 | `storyfork.background` | 웹 body 배경색 `color`. 같은 origin 검증 후 상태바 띠·탭 색에만 씀 |
| 앱 → 웹 | `storyfork.device` | Android 설치 UUID와 FCM `token`(권한이 꺼지면 `null`) |
| 앱 → 웹 | `storyfork.tap` | Android 푸시를 눌렀을 때 알림 `id` |

- 앱 → 웹 메시지는 `injectJavaScript`로 같은 origin일 때만 `storyfork:mobile` CustomEvent를 보냅니다.
- 처음 받은 목록·로그아웃 뒤·다른 계정으로 바뀐 뒤 첫 목록은 기준선만 만듭니다(기존 알림을 한꺼번에 띄우지 않음). 기준선은 메모리에만 있습니다.
- 형식이 다른 메시지는 무시합니다. 알림 권한은 로그인한 것을 안 뒤(첫 알림 목록) 한 번 요청합니다.

```mermaid
sequenceDiagram
  participant C as Core
  participant W as 웹 (WebView)
  participant A as 앱
  W->>A: storyfork.ready (account)
  C-->>W: SSE ready·changed
  W->>C: GET /api/v1/me/notifications
  W->>A: storyfork.notifications (userId, items)
  A->>A: zod 검증, 기준선과 비교
  A->>A: 새 읽지 않은 알림만 로컬 알림
  Note over A: 알림을 누르면
  A->>W: noticeTarget 경로로 이동
```

## Android FCM 흐름

```mermaid
sequenceDiagram
  participant A as 앱 (Android)
  participant W as 웹 (WebView)
  participant C as Core
  participant S as AWS SNS → FCM
  A->>A: storyfork 채널 생성, 권한 요청
  A->>A: getDevicePushTokenAsync
  A->>W: storyfork.device (installationId, token)
  W->>C: GET /api/v1/auth/sessions (현재 세션)
  W->>C: POST /api/v1/me/push-devices
  Note over C: 알림 저장·커밋 뒤
  C->>S: 활성 기기에 발송 (summary, noticeId)
  S-->>A: 푸시 표시
  A->>W: 누르면 storyfork.tap (id)
  W->>C: 알림 조회·PATCH .../read
  W->>W: noticeTarget 경로로 이동
```

- 원격 푸시는 `MOBILE_GOOGLE_SERVICES_FILE`로 빌드했을 때만 켜집니다. 권한이 꺼지면 `token: null`을 보내 웹이 `DELETE /api/v1/me/push-devices/{installationId}`로 해제합니다.
- 토큰이 바뀌면 다시 보내 같은 설치의 토큰을 교체합니다. 앱이 foreground로 돌아올 때 다시 동기화합니다.
- 기기 한도·세션 폐기 시 해제·발송 규칙은 [Core 알림 SSE·푸시](../backend/core-service/README.md#알림-sse푸시)를 봅니다.

### 알림 확인용 `simctl push`

```bash
xcrun simctl push booted com.storyfork.app push-example.apns   # mobile/ 에서 실행
```

알림 권한을 허용한 앱에 배너가 뜨고 누르면 WebView가 `/work/<id>`로 이동합니다. 원격 알림 데이터는 expo-notifications 규칙대로 최상위 `body` 객체(`kind`·`targetType`·`targetId`)에 둡니다(로컬 알림은 앱이 `data`에 직접 담음).

## 시뮬레이터용 빌드 받기 (Mobile CD)

Xcode 없이 시연하려면 GitHub Release의 서명 없는 시뮬레이터용 `.app`을 설치합니다. 유료 Apple 계정이 없어 실기기·TestFlight 배포는 하지 않습니다.

1. [Releases의 `mobile-ios-latest`](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/releases/tag/mobile-ios-latest)(prerelease, **iOS 시뮬레이터 빌드 (develop)**)에서 `STORYFORK-ios-simulator.zip`을 받습니다.
2. 압축을 풀면 `STORYFORK.app`이 나옵니다.
3. 시뮬레이터를 켠 채 설치·실행합니다.

```bash
xcrun simctl install booted STORYFORK.app
xcrun simctl launch booted com.storyfork.app
```

| 항목 | 내용 |
|---|---|
| 웹 주소 | 빌드 때 번들에 박힘. 저장소 변수 `MOBILE_API_BASE_URL`이 있으면 그 값, 없으면 `http://localhost:5173`(릴리스 본문에 적힘). 기본값이면 같은 Mac에서 로컬 Compose를 띄운 시뮬레이터에서만 웹이 뜸 |
| 워크플로 | [`mobile-cd.yml`](../.github/workflows/mobile-cd.yml). develop CI가 성공하고 마지막 릴리스(태그의 커밋)와 비교해 `mobile/`이 달라졌으면 자동, Actions **Mobile CD → Run workflow → develop**이면 항상 빌드 |
| 빌드 순서 | macOS 러너에서 `npm ci` → `expo prebuild --platform ios --no-install` → `pod install` → `xcodebuild`(Release, `CODE_SIGNING_ALLOWED=NO`) → `ditto` |
| 릴리스 | 하나뿐. 새 빌드가 `.zip`을 교체하고 본문을 고친 뒤 마지막에 태그를 그 커밋으로 옮김. 본문의 커밋이 빌드 소스(첫 릴리스만 `--verify-tag` 때문에 태그를 먼저 만듦) |
| 실패 | 빌드가 실패하면 릴리스는 그대로. 릴리스 갱신이 실패하면 태그가 옮겨지지 않아 다음 실행이 다시 실음 |
| 권한 | `contents: write`는 릴리스를 올리는 job에만 |

## 오류·제한

| 상황 | 동작 |
|---|---|
| 웹 로딩 실패 | 오류 안내와 `다시 시도` |
| 보안 컨텍스트가 아닌 주소 | 웹 로그인 불가(위 웹 주소 규칙) |
| 앱을 내림(백그라운드) | 웹 SSE도 멈춰 알림이 오지 않음. 돌아오면 웹이 다시 연결·목록을 보내 그동안 생긴 알림이 그때 로컬 알림이 됨(재연결은 웹의 유휴 감시 시간만큼 걸릴 수 있음) |
| 앱을 종료했다 다시 켬 | 첫 목록이 기준선이라 그동안 생긴 알림은 띄우지 않음(웹 알림함·배지에는 있음) |
| iOS 원격 푸시 | 범위 밖. 유료 계정이 없어 APNs를 쓰지 않고 앱을 켜 둔 동안의 로컬 알림으로 대신함 |
| 앱 스토어 배포 | 범위 밖. 시연용 테스트 빌드만 |
| `expo run:ios`가 끝에 `System Events` 오류(-1743)로 exit 1 | 빌드·설치는 끝난 것. `npx expo start --port <빈 포트>`로 Metro를 띄우고 `xcrun simctl launch booted com.storyfork.app`(빌드 때 쓴 `--port`와 맞춤) |

## 결정 요약

- Expo 개발 빌드(`npx expo run:ios`·`run:android`)로 만듭니다.
- 로그인 상태는 웹의 HttpOnly 쿠키가 관리하고 SecureStore에는 Android 설치 UUID만 보관합니다.
- Android는 FCM 기기 토큰(`getDevicePushTokenAsync`)을 Core에 등록하고 Core는 AWS SNS → FCM V1으로 발송합니다(#89).
- 화면·알림 처리 로직은 한 코드로 쓰고 플랫폼 차이는 푸시 토큰 발급과 권한 요청에만 둡니다.

## 테스트

```bash
cd mobile && npx tsc --noEmit && npm test
```

- `npm test`는 `node --test`에 `--experimental-strip-types`를 주어 TypeScript를 바로 읽습니다(Node 22.13+, 22.18+·24+는 기본값). 테스트 러너 의존성이 없어 로직은 화면·네이티브와 분리한 순수 `.ts` 모듈에 둡니다.
- 단위 테스트 대상은 `bridge`·`arrivals`·`webview`·`tabs`·`appearance`·`notification`·`config`입니다. `src/notification.test.ts`는 웹 테스트와 같은 기대값으로 `noticeTarget`을 확인합니다.
- 화면 연결(`App.tsx`, `src/WebShell.tsx`, `src/TabBar.tsx`, `src/TabIcons.tsx`, `src/device.ts`, `src/useAndroidPush.ts`)은 단위 테스트 없이 시뮬레이터·에뮬레이터에서 확인합니다.
- CI는 `mobile/`이 바뀌면 같은 명령을 실행합니다.
- 포크의 CI를 `record_android=true`로 수동 실행하면 Android 에뮬레이터에서 WebView 로그인, 권한 허용, 실제 Core SSE의 로컬 알림, 대상 화면 이동, 읽음과 삭제를 검증하고 자바스크립트 번들을 포함한 APK와 녹화 영상을 artifact로 보관합니다. Firebase·SNS 설정 없이 실행합니다.
