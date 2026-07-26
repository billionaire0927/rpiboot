# CM 모듈 시스템 업데이터 (Python GUI)

CM3+/CM4 계열 장비를 RPIBOOT로 USB 마스 스토리지 모드로 부팅시키고,
Windows AutoPlay 팝업 없이 프로그램이 바로 점유하여 Win32DiskImager 방식으로
펌웨어/시스템 이미지를 기록하는 통합 GUI 도구.

## 사전 준비 (최초 1회)

### 자동 설정 (권장)

저장소 루트에서 Windows 명령 프롬프트를 **관리자 권한으로** 열고 실행하세요
(WinUSB 드라이버 설치에 관리자 권한이 필요합니다):

```
setup.bat
```

이 스크립트가 자동으로:
- Python 패키지 설치 (pywin32, WMI)
- usbboot 저장소 클론
- 공식 설치 프로그램(`win32\rpiboot_setup.exe`) 실행 → **WinUSB 드라이버** 설치
- 설치된 rpiboot 런타임을 **앱 상대경로(`cm_updater/rpiboot/`)로 복사**하여 번들화

를 수행합니다.

> **참고:** 공식 raspberrypi/usbboot는 Windows에서 CMake로 빌드하지 않습니다.
> 저장소 안의 미리 빌드된 공식 설치 프로그램을 사용하며, 이 설치 프로그램은
> rpiboot.exe와 CM 모듈 인식에 **반드시 필요한 WinUSB 드라이버**를 설치합니다.
> setup.bat은 여기서 rpiboot 런타임을 앱 폴더로 복사해, 배포 시 앱이
> 자기완결적으로 동작하도록 만듭니다.

**rpiboot.exe 참조 경로 (main.py 기준 상대경로, 번들):**
```
cm_updater/rpiboot/rpiboot.exe
```
PyInstaller 등으로 exe 패키징 시에는 실행 파일과 같은 폴더의 `rpiboot/`를 참조합니다.

**배포 시:** `cm_updater/rpiboot/` 폴더를 앱과 함께 포함하면 rpiboot.exe는
따로 설치할 필요가 없습니다. 다만 **WinUSB 드라이버는 각 대상 PC에서 1회
설치**해야 합니다(USB 장치 드라이버라 상대경로 번들로 대체 불가). 이때는
`cm_updater/rpiboot/rpiboot_setup.exe` 또는 원본 설치 프로그램을 실행하세요.

필요한 도구:
- Git for Windows: https://git-scm.com/download/win
- Python 3: https://www.python.org/downloads/ (설치 시 "Add python.exe to PATH" 체크)

### 수동 설정 (선택)

자동 설정 대신 수동으로 진행하려면:

#### 1. rpiboot.exe + 드라이버 설치
```
git clone --depth=1 https://github.com/raspberrypi/usbboot
```
클론한 `usbboot\win32\rpiboot_setup.exe`를 실행해 드라이버 설치를 완료하세요.
설치 후 `C:\Program Files (x86)\Raspberry Pi\` 내용을 이 프로젝트의
`cm_updater\rpiboot\` 폴더로 복사하세요. 프로그램은 이 상대경로
(`cm_updater/rpiboot/rpiboot.exe`)를 참조하므로 경로를 따로 지정할 필요가 없습니다.

#### 2. 파이썬 패키지 설치
```
py -m pip install -r cm_updater/requirements.txt
```

(pywin32 설치 후 `py -m pywin32_postinstall -install` 필요할 수 있음)

### 관리자 권한으로 실행
물리 디스크 raw 접근 및 볼륨 잠금(FSCTL_LOCK_VOLUME)에는 관리자 권한이
필요합니다. `main.py`를 관리자 권한 명령 프롬프트에서 실행하거나,
exe로 패키징 시 매니페스트에 `requireAdministrator`를 지정하세요.

## 실행 (개발 모드)

```
py main.py
```
관리자 권한이 아니면 자동으로 UAC를 띄워 재실행합니다.

## exe 빌드 / 배포

단일 실행 파일로 패키징하려면 `cm_updater` 폴더에서:

```
py -m PyInstaller cm_updater.spec
```

결과: **`dist\CMUpdater.exe`** (단일 파일, 약 64MB)

- `rpiboot/` 런타임(부트파일·cygwin DLL 등) 전체가 exe 안에 번들됩니다.
  따라서 배포는 **이 exe 파일 하나만** 전달하면 됩니다.
- 실행 시 관리자 권한을 자동 요청합니다(`uac_admin`, raw 디스크 쓰기에 필수).
- **대상 PC에는 WinUSB 드라이버만 1회 설치**하면 됩니다(USB 장치 드라이버라
  exe에 번들해도 자동 설치되지 않음). 드라이버는 usbboot의
  `win32\rpiboot_setup.exe` 또는 `rpiboot/usb_driver\` 로 설치합니다.

> 빌드 전제: `py -m pip install -r requirements.txt` 로 의존성(PyInstaller 포함)이
> 설치돼 있고, `cm_updater\rpiboot\` 에 rpiboot 런타임이 채워져 있어야 합니다
> (없으면 위 "사전 준비" 참고).

## 흐름

1. CM 모듈(CM3+/CM4) 선택 (rpiboot.exe는 번들 상대경로를 자동 참조하므로 지정 불필요)
2. "RPIBOOT 시작" 클릭 → 장비가 USB 마스 스토리지로 부팅
   (CM4는 `-d mass-storage-gadget64` 옵션으로 부팅)
3. `IQueryCancelAutoPlay` 등록으로 AutoPlay 팝업을 사전 차단 + 백그라운드
   감시 스레드가 새 이동식 드라이브를 감지
4. 물리 디스크 정보(모델/용량)가 화면에 표시되면 이미지 파일 선택
5. "이미지 기록 시작" → 확인창 → Win32DiskImager와 동일한 방식(락 → 언마운트
   → raw 섹터 쓰기 → flush)으로 기록 → **완료 팝업**

## 알려진 제한 사항 / TODO

- **AutoPlay 억제 방식**: 현재는 "감지 후 즉시 점유" 폴링 방식(방법 3)만
  구현되어 있습니다. 더 확실한 억제가 필요하면 `IQueryCancelAutoPlay` COM
  등록 방식(방법 1)을 추가 구현하는 것을 권장합니다. 설치형 배포 시
  COM 등록이 한 번만 되면 되므로 더 안정적입니다.
- **CM3+ 부트 옵션**: `rpiboot_wrapper.py`의 `_build_args()`에서 CM3+용
  레거시 부트파일 디렉토리 옵션이 필요한 경우 usbboot 빌드 버전에 맞춰
  `-d <dir>` 인자를 추가해야 합니다. 사용 중인 usbboot 버전의
  `rpiboot.exe --help` 출력을 먼저 확인하세요.
- **이미지 읽기(백업) 기능**: `disk_imager.read_disk_to_image()` 함수는
  구현되어 있으나 GUI에는 아직 버튼이 연결되어 있지 않습니다. 필요하면
  "읽기" 버튼을 추가해 연결하면 됩니다.
- 실제 CM3+/CM4 하드웨어와 usbboot 버전에 따라 부팅 성공률/타이밍이
  달라질 수 있으니, 초기 통합 테스트 시 로그 창을 유심히 확인하세요.

## 파일 구성

```
.
├── setup.bat             # 초기 설정 (usbboot 클론 + 공식 설치 프로그램 실행)
└── cm_updater/
    ├── main.py              # GUI 진입점
    ├── rpiboot_wrapper.py    # rpiboot.exe 서브프로세스 래퍼
    ├── autoplay_guard.py     # 이동식 드라이브 감지 + 선점(AutoPlay 억제)
    ├── disk_imager.py        # raw 이미지 기록/읽기 (Win32DiskImager 방식)
    ├── config.py             # 설정 저장/로드 + rpiboot.exe 상대경로 정의
    ├── requirements.txt      # Python 패키지 의존성
    ├── rpiboot/              # (setup.bat 실행 후 생성) 번들된 rpiboot 런타임
    │   ├── rpiboot.exe       #   ← 프로그램이 참조하는 상대경로
    │   ├── cygwin1.dll
    │   ├── msd/              #   부트파일
    │   └── ...
    ├── bin/                  # (setup.bat 실행 후 생성) usbboot 클론(설치 소스)
    │   └── usbboot/
    └── README.md

# 프로그램이 참조하는 rpiboot.exe 상대 경로 (main.py 기준):
#   cm_updater/rpiboot/rpiboot.exe
```
