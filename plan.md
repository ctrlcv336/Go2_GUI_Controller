# Unitree Go2 Python GUI 컨트롤러 구현 계획서

본 문서는 MCP 서버를 거치지 않고, Python 내장 GUI 라이브러리(`Tkinter`)와 `subprocess`를 이용하여 직접 ROS 2 토픽 명령을 전송하는 **독립형 데스크톱 리모컨 애플리케이션**의 상세 구현 계획입니다.

## 🎯 목표 (Goal Description)
터미널에서 수동으로 입력하던 복잡한 ROS 2 제어 명령어(`ros2 topic pub ...`)를 파이썬 GUI 버튼과 1:1로 매핑하여 누구나 직관적이고 빠르게 로봇(Unitree Go2)의 이동 및 동작을 제어할 수 있는 가벼운 데스크톱 애플리케이션(`go2_gui_controller.py`)을 개발합니다.

## 🛠️ 기술 스택 및 구조 (Architecture & Tech Stack)
- **GUI 프레임워크:** `tkinter` (파이썬 표준 라이브러리로 별도 설치가 필요 없어 배포와 실행이 매우 간편함)
- **명령 실행 모듈:** `subprocess` (비동기 백그라운드 쉘 명령어 실행)
- **대상 시스템:** Ubuntu/Linux 계열 ROS 2 (Humble 등) 환경

## 📋 핵심 구성 요소 설계 (Component Design)

### 1. 전역 환경 설정 부분 (Config)
명령어 실행 전 항상 ROS 2 환경을 불러와야 하므로, 공통 설정 경로 상수를 정의합니다.
- `SETUP_SCRIPT`: `/home/jnu/unitree_ros2/setup.sh`
- `BASE_CMD`: `source {SETUP_SCRIPT} && ros2 topic pub /wirelesscontroller unitree_go/msg/WirelessController`
- `TOPIC_NAME`: `/wirelesscontroller`
- `MSG_TYPE`: `unitree_go/msg/WirelessController`

### 2. 명령어 실행기 함수 부분 (Command Executor)
`subprocess.Popen`을 활용하여 메인 GUI 스레드가 멈추지(Blocking) 않도록 비동기로 터미널 명령을 쏘는 핵심 역할을 하는 함수입니다.
```python
def send_command(lx=0.0, ly=0.0, rx=0.0, ry=0.0, keys=0, duration_sec=1):
    # 속도 제어 명령어인지, 단발성 동작(앉기 등) 명령어인지 구분하여 ROS 2 명령 조립
    # subprocess.Popen(cmd, shell=True, executable='/bin/bash') 호출
```

#### 2-1. 메시지 포맷 고정 (필수)
`unitree_go/msg/WirelessController` 발행 payload는 아래 5개 필드를 사용합니다.
```yaml
{lx: <float>, ly: <float>, rx: <float>, ry: <float>, keys: <int>}
```

#### 2-2. GUI 입력값 -> 메시지 필드 매핑 (필수)
- `linear_x`(전/후 m/s) -> `ly`
- `linear_y`(좌/우 m/s) -> `lx`
- `yaw`(rad/s) -> `rx` (부호 반전: `rx = -yaw`)
- `pitch`(rad/s) -> `ry`

#### 2-3. 정규화/클램프 규칙 (필수)
MCP 서버 기준과 맞추기 위해 속도 계열 입력은 아래 규칙을 적용합니다.
1. 각 입력값을 `[-3.7, 3.7]`로 클램프
2. 클램프된 값을 `3.7`로 나누어 `[-1.0, 1.0]`으로 변환

예:
```python
def norm(v: float) -> float:
    v = max(-3.7, min(3.7, v))
    return v / 3.7
```

#### 2-4. 발행 옵션 규칙 (필수)
- `duration_sec > 0`: `-r 10 --times int(10 * duration_sec)` 사용
- `duration_sec <= 0`: `-1`(단발 1회) 사용

### 3. 기능 및 UI 버튼 매핑 설계 (UI & Key Mapping)
사용자의 편의를 위해 UI 레이아웃을 크게 3구역으로 나눕니다.

- **[구역 A] 속도 설정 패널 (Speed Control Panel)**
  - 슬라이더(`Scale` 위젯) 또는 라디오 버튼 제공.
  - 예: 0.5 m/s, 1.0 m/s, 1.5 m/s 선택 시 내부 변수(`current_speed`) 업데이트.

- **[구역 B] 방향 이동 패널 (Direction Panel - 십자 패드 형태)**
  - **전진 (↑):** `ly = current_speed`, 지속시간 2~3초
  - **후진 (↓):** `ly = -current_speed`
  - **좌/우 이동 (←/→):** `lx = -current_speed` / `v = current_speed`
  - **좌/우 회전 (↻/↺):** `rx = -current_speed` / `rx = current_speed`
  - **정지 (🛑):** 모든 값을 `0`으로 전송해 즉시 정지.

- **[구역 C] 특수 동작 패널 (Action Panel)**
  - **일어서기 (Stand):** `keys=1056` (1회 전송)
  - **앉기 (Sit):** `keys=513` (1회 전송)
  - **악수하기 (Shake):** `keys=528` (1회 전송)

## 📁 제안하는 파일 구조
새로운 폴더나 현재 폴더 내에 단일 파일 형태로 작성합니다.
```text
/home/jnu/go2_gui_controller/
└── go2_gui_app.py      # 메인 실행 스크립트 (모든 로직 포함)
```

## 🧪 검증 계획 (Verification Plan)
1. **[Dry Run 테스트]:** 실제 로봇에 연결하기 전, `subprocess`로 명령어 문자열이 콘솔 창(Terminal)에 올바르게 포맷되어 출력(print)되는지 먼저 UI 동작과 변수 값을 검증합니다.
2. **[동작 연동 테스트]:** 스크립트를 실제 환경에서 `python3 go2_gui_app.py`로 실행하여:
   - 전진 버튼 클릭 시 로봇이 설정된 속도로 전진하는가?
   - 앉기/일어서기 버튼 클릭 시 즉각적으로 상태가 전환되는가?
   - 버튼을 눌렀을 때 GUI 화면이 응답 없음(프리징) 상태에 빠지지 않는가? (비동기 특성 확인)

## 🧱 추가 구현 구조 (Implementation-Ready Structure)

### A. 권장 내부 모듈 구조 (단일 파일 내 클래스 분리)
`go2_gui_app.py` 한 파일 안에서 아래 클래스로 역할을 분리합니다.

1. `AppConfig`
- `SETUP_SCRIPT`, `TOPIC_NAME`, `MSG_TYPE`, `DEFAULT_SPEED`, `MAX_SPEED`, `DEFAULT_DURATION_SEC`
- 환경 검증 함수: `validate_environment()`

2. `ControllerState`
- 상태값: `current_speed`, `is_emergency_stop`, `last_command_at`, `active_processes`
- 상태 갱신 함수: `set_speed()`, `mark_command_sent()`, `clear_processes()`

3. `CommandBuilder`
- 역할: ROS2 명령 문자열 생성 전담
- 핵심 함수:
  - `build_motion_cmd(lx, ly, rx, ry, duration_sec)`
  - `build_action_cmd(keys)`
  - `build_stop_cmd()`
- 주의: 실제 `unitree_go/msg/WirelessController` 필드명과 타입을 먼저 확인 후 반영

4. `CommandRunner`
- 역할: `subprocess.Popen` 실행/종료/에러처리
- 핵심 함수:
  - `run_async(cmd)`
  - `terminate_all_publishers()`
  - `run_with_timeout(cmd, timeout_sec)`
- 원칙: 이동 명령 중복 실행 방지, 정지 명령 최우선 처리

5. `Go2ControllerUI`
- 역할: Tkinter 레이아웃/버튼 이벤트 연결
- 패널:
  - 속도 패널
  - 방향 패널
  - 액션 패널
  - 상태 표시줄 (`Ready`, `Sending`, `Stopped`, `Error`)

### B. 실행 흐름 (Runtime Flow)
1. 앱 시작 시 `validate_environment()`로 `setup.sh` 존재 및 접근성 확인
2. UI 초기화 및 버튼 핸들러 등록
3. 버튼 이벤트 발생 시:
   - 입력값 검증(속도 범위, duration 최소값)
   - 기존 이동 프로세스 정리(필요 시)
   - 명령 생성 → 비동기 실행
   - 상태 표시줄 갱신
4. `STOP` 클릭 시:
   - 실행 중 퍼블리셔 종료
   - 0값 정지 명령 즉시 전송
   - `is_emergency_stop=True` 갱신
5. 앱 종료 시 모든 자식 프로세스 정리 후 종료

### C. 안전성 규칙 (Safety Rules)
1. 속도 상한 고정: `0 <= abs(speed) <= MAX_SPEED`
2. 명령 디바운스: 짧은 시간(예: 100~200ms) 내 동일 명령 재전송 제한
3. 액션 명령(`Sit`, `Stand`, `Shake`) 전 이동 명령 자동 정지
4. 예외 발생 시 즉시 상태바/팝업으로 사용자에게 오류 노출
5. `setup.sh` 또는 `ros2` 명령 실패 시 재시도 안내 문구 제공
6. STOP은 `keys=0` 정지 메시지를 최소 3회(`-r 10 --times 3`) 발행해 정지 반영률 확보

### D. 오류 처리 및 로깅 구조
- GUI 상태바: 최근 명령/오류 요약
- 콘솔 로그: 실행 명령 원문, 종료 코드, stderr
- 권장 함수:
  - `log_info(msg)`
  - `log_error(msg, exc=None)`

### E. 구현 단계 (Milestone)
1. **M1 - 골격 구현**
- Tkinter 창, 버튼, 속도 슬라이더, 상태바
- 더미 핸들러 연결

2. **M2 - 명령 생성/실행기 연결**
- `CommandBuilder`, `CommandRunner` 구현
- Dry-run 토글 모드 추가

3. **M3 - 안전장치 적용**
- STOP 우선 처리
- 프로세스 중복 방지
- 디바운스 추가

4. **M4 - 실제 연동 테스트**
- 이동/정지/액션 시나리오 점검
- 실패 시나리오 점검(`setup.sh` 누락, ROS 환경 미로드)

### F. 확장 가능한 파일 구조 (선택)
초기엔 단일 파일로 시작하되, 안정화 후 아래처럼 분리 가능합니다.
```text
/home/jnu/go2_gui_controller/
├── go2_gui_app.py
├── controller/
│   ├── config.py
│   ├── state.py
│   ├── command_builder.py
│   ├── command_runner.py
│   └── ui.py
└── tests/
    ├── test_command_builder.py
    └── test_state.py
```

## ✅ 실행 가능성 기준 (Go/No-Go Checklist)
- [ ] `unitree_go/msg/WirelessController` 필드 스키마 확인 완료
- [ ] `source /home/jnu/unitree_ros2/setup.sh` 수동 실행 성공
- [ ] `ros2 topic pub /wirelesscontroller ...` 단일 명령 수동 검증 완료
- [ ] GUI 버튼 1회 클릭당 1개의 의도된 프로세스만 실행됨
- [ ] STOP 명령이 1초 이내 반영됨
- [ ] 예외 발생 시 GUI가 멈추지 않고 오류 메시지 출력
