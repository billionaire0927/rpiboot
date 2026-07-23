"""
rpiboot_wrapper.py

공식 raspberrypi/usbboot 저장소에서 빌드한 rpiboot.exe를 감싸는 래퍼.

왜 rpiboot.exe를 그대로 쓰는가?
- CM3+/CM4는 nRPIBOOT 핀을 GND로 묶은 상태에서 전원을 넣으면 USB 부트 모드로
  진입하고, 호스트가 2차 부트로더(bootcode.bin 또는 EEPROM 기반 stage2)를
  주입해줘야 이동식 디스크(마스 스토리지)로 마운트됨.
- 이 시퀀스는 SoC별(2837 / 2711 / 2712)로 다르고 타이밍에 민감해서
  공식 저장소의 검증된 구현을 그대로 쓰는 게 안전함.
  참고: https://github.com/raspberrypi/usbboot

사전 준비 (1회):
  git clone https://github.com/raspberrypi/usbboot
  Windows에서 CMake + Visual Studio(or MinGW)로 빌드 -> rpiboot.exe 생성
  생성된 rpiboot.exe 경로를 config에 저장 (GUI에서 "rpiboot.exe 찾기" 버튼으로 지정)

CM 모듈별 옵션:
  - CM4 는 기본 옵션으로 충분한 경우가 많음: `rpiboot.exe`
  - CM3+ 는 구형 부트코드 경로가 필요할 수 있어 `-d <bootfiles_dir>` 옵션으로
    usbboot/msd 폴더를 지정해야 하는 경우가 있음 (레포 버전에 따라 다름)
"""
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class BootResult:
    success: bool
    message: str


class RpibootRunner:
    """
    rpiboot.exe를 백그라운드 스레드에서 실행하고 상태를 콜백으로 알려주는 클래스.
    GUI 스레드를 막지 않기 위해 반드시 별도 스레드에서 실행한다.
    """

    def __init__(self, rpiboot_path: str, cm_module: str = "CM4"):
        self.rpiboot_path = rpiboot_path
        self.cm_module = cm_module
        self._process: Optional[subprocess.Popen] = None
        self._stop_flag = False

    def _build_args(self) -> list:
        args = [self.rpiboot_path]
        # CM3+ 계열에서 구형 부트파일 세트가 필요한 경우를 대비한 옵션 자리.
        # 실제 usbboot 빌드 버전에 따라 -d 옵션 필요 여부가 다르므로
        # rpiboot.exe --help 결과를 보고 맞춰 조정할 것.
        if self.cm_module == "CM3+":
            pass  # 필요 시 args += ["-d", "<legacy_msd_dir>"]
        return args

    def run(self, on_output: Callable[[str], None], on_done: Callable[[BootResult], None]) -> None:
        """
        rpiboot 실행. 완료(성공/실패/타임아웃)까지 블로킹되므로
        반드시 threading.Thread(target=runner.run, ...)로 호출해야 함.
        """
        if not self.rpiboot_path:
            on_done(BootResult(False, "rpiboot.exe 경로가 설정되지 않았습니다."))
            return

        args = self._build_args()
        on_output(f"실행: {' '.join(args)}")

        try:
            self._process = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except FileNotFoundError:
            on_done(BootResult(False, "rpiboot.exe를 찾을 수 없습니다. 경로를 확인하세요."))
            return
        except OSError as e:
            on_done(BootResult(False, f"실행 실패: {e}"))
            return

        # 표준 출력 실시간 스트리밍
        assert self._process.stdout is not None
        for line in self._process.stdout:
            if self._stop_flag:
                self._process.terminate()
                on_done(BootResult(False, "사용자가 중단했습니다."))
                return
            line = line.rstrip()
            if line:
                on_output(line)

        ret = self._process.wait()
        if ret == 0:
            on_done(BootResult(True, "부팅 완료. 이동식 디스크 마운트를 확인하세요."))
        else:
            on_done(BootResult(False, f"rpiboot가 오류 코드 {ret}로 종료됨."))

    def stop(self) -> None:
        self._stop_flag = True
        if self._process and self._process.poll() is None:
            self._process.terminate()
