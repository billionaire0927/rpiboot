# CM 모듈 시스템 업데이터 (Python GUI)

CM3+/CM4 계열 장비를 RPIBOOT로 USB 마스 스토리지 모드로 부팅시키고,
Windows AutoPlay 팝업 없이 프로그램이 바로 점유하여 Win32DiskImager 방식으로
펌웨어/시스템 이미지를 기록하는 통합 GUI 도구.

## 사전 준비 (최초 1회)

### 자동 설정 (권장)

저장소 루트에서 Windows 명령 프롬프트(관리자)를 열고 실행하세요:

```
setup.bat
```

이 스크립트가 자동으로:
- Python 패키지 설치 (pywin32, WMI)
- rpiboot 저장소 클론
- CMake로 빌드
- rpiboot.exe 위치 확인 및 출력

를 수행합니다. **CMake와 Visual Studio 또는 MinGW가 미리 설치되어 있어야 합니다.**

필요한 도구:
- CMake: https://cmake.org/download/
- Visual Studio 2022 (또는 MinGW): https://visualstudio.microsoft.com/
- Git for Windows

### 수동 설정 (선택)

자동 설정 대신 수동으로 진행하려면:

#### 1. rpiboot.exe 빌드
```
git clone --depth=1 https://github.com/raspberrypi/usbboot
cd usbboot
mkdir build && cd build
cmake ..
cmake --build . --config Release
```

빌드 결과물 `rpiboot.exe` 경로를 GUI의 "rpiboot.exe 경로" 필드에 지정하세요.

#### 2. 파이썬 패키지 설치
```
pip install -r cm_updater/requirements.txt
```

(pywin32 설치 후 `python Scripts/pywin32_postinstall.py -install` 필요할 수 있음)

### 관리자 권한으로 실행
물리 디스크 raw 접근 및 볼륨 잠금(FSCTL_LOCK_VOLUME)에는 관리자 권한이
필요합니다. `main.py`를 관리자 권한 명령 프롬프트에서 실행하거나,
exe로 패키징 시 매니페스트에 `requireAdministrator`를 지정하세요.

## 실행

```
python main.py
```

## 흐름

1. CM 모듈(CM3+/CM4) 선택, rpiboot.exe 경로 지정 (자동 저장됨)
2. "RPIBOOT 시작" 클릭 → 장비가 USB 마스 스토리지로 부팅
3. 백그라운드 감시 스레드가 새 이동식 드라이브를 감지하는 즉시 핸들을 점유해
   AutoPlay 팝업이 뜨기 전에 선점 (100% 보장은 아니며 타이밍 의존)
4. 물리 디스크 정보(모델/용량)가 화면에 표시되면 이미지 파일 선택
5. "이미지 기록 시작" → 확인창 → Win32DiskImager와 동일한 방식(락 → 언마운트
   → raw 섹터 쓰기)으로 기록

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
├── setup.bat             # 초기 설정 스크립트 (자동으로 rpiboot 클론/빌드)
└── cm_updater/
    ├── main.py              # GUI 진입점
    ├── rpiboot_wrapper.py    # rpiboot.exe 서브프로세스 래퍼
    ├── autoplay_guard.py     # 이동식 드라이브 감지 + 선점(AutoPlay 억제)
    ├── disk_imager.py        # raw 이미지 기록/읽기 (Win32DiskImager 방식)
    ├── config.py             # 설정 저장/로드 (CM 모듈 선택 등)
    ├── requirements.txt      # Python 패키지 의존성
    ├── bin/                  # (setup.bat 실행 후 생성)
    │   └── usbboot/          # rpiboot 저장소 (클론된 후 빌드됨)
    │       └── build/
    │           └── Release/
    │               └── rpiboot.exe
    └── README.md
```
