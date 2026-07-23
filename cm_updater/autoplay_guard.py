"""
autoplay_guard.py

이동식 디스크(CM 모듈이 USB 마스 스토리지로 마운트된 것)가 나타나는 순간을
감지하고, Windows AutoPlay 팝업이 뜨기 전에 프로그램이 먼저 그 볼륨을
점유(파일 핸들 오픈)해서 사용자에게 팝업이 뜨지 않도록 함.

이전 대화에서 논의한 "방법 3 (마운트 감지 후 선점)"을 구현.
공식적인 방법(IQueryCancelAutoPlay COM 등록)은 COM 서버 등록 절차가 필요해서
설치형 배포에는 더 적합하지만, 여기서는 빠르게 동작하는 폴링 기반 방식으로 구현.

동작 방식:
  1. WMI(win32com)로 새로 연결된 논리 드라이브(볼륨)를 폴링 감지
  2. 새 볼륨이 나타나면 즉시 win32file.CreateFile로 해당 볼륨에 대한
     핸들을 열어 점유 -> Explorer의 AutoPlay 다이얼로그가 뜨기 전에
     대부분의 경우 선점 가능 (100% 보장은 아님, 타이밍 의존)
  3. 이미지 쓰기가 끝나면 핸들을 반드시 해제해야 사용자가 다시 드라이브 사용 가능
"""
import time
import threading
from typing import Callable, Optional

import win32file
import win32con
import pywintypes


class DriveWatcher:
    """
    새로운 이동식 드라이브(볼륨)가 나타나는지 주기적으로 감시하고,
    감지 즉시 핸들을 열어 점유한다.
    """

    def __init__(self, poll_interval: float = 0.3):
        self.poll_interval = poll_interval
        self._known_drives: set[str] = set()
        self._stop_event = threading.Event()
        self._held_handle: Optional[int] = None
        self._held_drive_letter: Optional[str] = None

    def _get_removable_drives(self) -> set[str]:
        """현재 연결된 이동식 드라이브 문자 목록 (예: {'E:\\\\'})"""
        drives = set()
        bitmask = win32file.GetLogicalDrives()
        for i in range(26):
            if bitmask & (1 << i):
                letter = f"{chr(65 + i)}:\\"
                try:
                    drive_type = win32file.GetDriveType(letter)
                    if drive_type == win32con.DRIVE_REMOVABLE:
                        drives.add(letter)
                except pywintypes.error:
                    continue
        return drives

    def _seize_drive(self, drive_letter: str) -> bool:
        """
        새로 나타난 드라이브의 볼륨 핸들을 열어 점유.
        FILE_SHARE_READ/WRITE를 주지 않으면 Explorer가 AutoPlay 다이얼로그를
        띄우기 전에 볼륨 접근이 막혀 팝업이 억제되는 경우가 많음.
        """
        volume_path = f"\\\\.\\{drive_letter[:2]}"  # 예: \\.\E:
        try:
            handle = win32file.CreateFile(
                volume_path,
                win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                0,  # 공유 없음 -> 다른 프로세스(Explorer autoplay 포함)의 접근 차단
                None,
                win32con.OPEN_EXISTING,
                0,
                None,
            )
            self._held_handle = handle
            self._held_drive_letter = drive_letter
            return True
        except pywintypes.error as e:
            # 이미 다른 프로세스가 점유 중이거나(=늦음), 권한 문제
            print(f"[autoplay_guard] 드라이브 점유 실패: {e}")
            return False

    def release(self) -> None:
        """점유 중인 핸들 해제. 이미지 쓰기 작업 시작 전이나 종료 후 반드시 호출."""
        if self._held_handle is not None:
            try:
                win32file.CloseHandle(self._held_handle)
            except pywintypes.error:
                pass
            self._held_handle = None
            self._held_drive_letter = None

    def start(self, on_new_drive: Callable[[str], None]) -> None:
        """
        새 이동식 드라이브 감지를 시작. 감지 즉시 점유하고 on_new_drive 콜백 호출.
        반드시 별도 스레드에서 호출할 것.
        """
        self._known_drives = self._get_removable_drives()
        self._stop_event.clear()

        while not self._stop_event.is_set():
            current = self._get_removable_drives()
            new_drives = current - self._known_drives
            for d in new_drives:
                seized = self._seize_drive(d)
                status = "점유 성공" if seized else "점유 실패(팝업이 떴을 수 있음)"
                print(f"[autoplay_guard] 새 드라이브 감지: {d} -> {status}")
                on_new_drive(d)
            self._known_drives = current
            time.sleep(self.poll_interval)

    def stop(self) -> None:
        self._stop_event.set()

    @property
    def held_drive_letter(self) -> Optional[str]:
        return self._held_drive_letter
