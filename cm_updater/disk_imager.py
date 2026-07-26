"""
disk_imager.py

Win32DiskImager (https://sourceforge.net/projects/win32diskimager/) 와 동일한
매커니즘: \\\\.\\PhysicalDriveN 에 대해 raw 섹터 단위로 이미지 파일을
읽거나 쓴다. Win32DiskImager 자체는 Qt/C++ 이지만, 핵심 로직(디스크 락 ->
언마운트 -> raw read/write -> 언락)은 동일하게 재현.

주의:
- 관리자 권한 필요 (물리 디스크 raw 접근)
- 잘못된 PhysicalDrive 번호를 쓰면 시스템 디스크를 덮어써 데이터가
  파괴될 수 있으므로 GUI에서 대상 디스크 확인 절차(크기/모델명 표시)가 필수.
"""
import ctypes
import string
import threading
from dataclasses import dataclass
from typing import Callable, Optional

import win32file
import win32con
import winioctlcon
import pywintypes

SECTOR_SIZE = 512
CHUNK_SECTORS = 2048  # 한 번에 읽고 쓰는 섹터 수 (약 1MB 단위)
CHUNK_SIZE = SECTOR_SIZE * CHUNK_SECTORS


@dataclass
class DiskInfo:
    physical_drive: str   # 예: "\\\\.\\PhysicalDrive2"
    number: int
    size_bytes: int
    model: str
    drive_letters: list   # 이 물리 디스크에 매핑된 논리 드라이브 문자들


def list_physical_disks() -> list:
    """
    현재 시스템에 연결된 물리 디스크 목록을 반환.
    실무에서는 WMI(win32com.client)로 모델명/크기를 가져오는 것이 더 정확하지만,
    여기서는 win32file 만으로 기본 정보를 수집.
    """
    import wmi  # pip install WMI

    disks = []
    c = wmi.WMI()
    for disk in c.Win32_DiskDrive():
        try:
            number = int(disk.Index)
        except (TypeError, ValueError):
            continue
        size = int(disk.Size) if disk.Size else 0
        model = disk.Model or "Unknown"

        # 이 물리 디스크에 연결된 논리 드라이브 문자 찾기
        letters = []
        for partition in disk.associators("Win32_DiskDriveToDiskPartition"):
            for logical in partition.associators("Win32_LogicalDiskToPartition"):
                letters.append(logical.DeviceID + "\\")

        disks.append(
            DiskInfo(
                physical_drive=f"\\\\.\\PhysicalDrive{number}",
                number=number,
                size_bytes=size,
                model=model,
                drive_letters=letters,
            )
        )
    return disks


def _open_volume_for_write(letter: str):
    """볼륨을 잠그고(FSCTL_LOCK_VOLUME) 마운트 해제(FSCTL_DISMOUNT_VOLUME)."""
    vol_path = f"\\\\.\\{letter[:2]}"
    handle = win32file.CreateFile(
        vol_path,
        win32con.GENERIC_READ | win32con.GENERIC_WRITE,
        win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
        None,
        win32con.OPEN_EXISTING,
        0,
        None,
    )
    win32file.DeviceIoControl(handle, winioctlcon.FSCTL_LOCK_VOLUME, None, 0)
    win32file.DeviceIoControl(handle, winioctlcon.FSCTL_DISMOUNT_VOLUME, None, 0)
    return handle


def write_image_to_disk(
    image_path: str,
    disk: DiskInfo,
    on_progress: Callable[[int, int], None],
    on_done: Callable[[bool, str], None],
    cancel_flag: Optional[threading.Event] = None,
) -> None:
    """
    이미지 파일을 물리 디스크에 raw로 기록.
    on_progress(written_bytes, total_bytes) 콜백으로 진행률 보고.
    반드시 별도 스레드에서 호출할 것 (블로킹 I/O).
    """
    try:
        import os

        total = os.path.getsize(image_path)

        # 1. 관련 논리 드라이브들 잠그고 언마운트
        volume_handles = []
        for letter in disk.drive_letters:
            try:
                volume_handles.append(_open_volume_for_write(letter))
            except pywintypes.error as e:
                on_done(False, f"볼륨 잠금 실패 ({letter}): {e}")
                return

        # 2. 물리 디스크 오픈
        disk_handle = win32file.CreateFile(
            disk.physical_drive,
            win32con.GENERIC_WRITE,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
            None,
            win32con.OPEN_EXISTING,
            0,
            None,
        )

        written = 0
        cancelled = False
        with open(image_path, "rb") as f:
            while True:
                if cancel_flag is not None and cancel_flag.is_set():
                    cancelled = True
                    break

                chunk = f.read(CHUNK_SIZE)
                if not chunk:
                    break  # EOF -> 정상 완료

                # 섹터 크기 정렬 (마지막 청크가 512바이트 배수가 아닐 경우 패딩)
                if len(chunk) % SECTOR_SIZE != 0:
                    pad = SECTOR_SIZE - (len(chunk) % SECTOR_SIZE)
                    chunk += b"\x00" * pad

                win32file.WriteFile(disk_handle, chunk)
                written += len(chunk)
                on_progress(written, total)

        # 캐시에만 남지 않도록 실제 디바이스에 반영 후 핸들 정리
        if not cancelled:
            win32file.FlushFileBuffers(disk_handle)
        win32file.CloseHandle(disk_handle)
        for h in volume_handles:
            win32file.CloseHandle(h)

        # 핸들/볼륨 정리까지 끝난 뒤에 결과 통보
        if cancelled:
            on_done(False, "사용자가 취소했습니다.")
        else:
            mb = written // (1024 * 1024)
            on_done(True, f"이미지 기록이 완료되었습니다. ({mb}MB 기록)")

    except (OSError, pywintypes.error) as e:
        on_done(False, f"오류 발생: {e}")


def read_disk_to_image(
    disk: DiskInfo,
    image_path: str,
    read_size_bytes: int,
    on_progress: Callable[[int, int], None],
    on_done: Callable[[bool, str], None],
    cancel_flag: Optional[threading.Event] = None,
) -> None:
    """
    물리 디스크 내용을 이미지 파일로 raw 읽기 (백업 용도).
    read_size_bytes: 몇 바이트까지 읽을지 (전체 디스크 용량 또는 사용자가
    지정한 크기). 별도 스레드에서 호출할 것.
    """
    try:
        disk_handle = win32file.CreateFile(
            disk.physical_drive,
            win32con.GENERIC_READ,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
            None,
            win32con.OPEN_EXISTING,
            0,
            None,
        )

        read_total = 0
        with open(image_path, "wb") as out_f:
            while read_total < read_size_bytes:
                if cancel_flag is not None and cancel_flag.is_set():
                    on_done(False, "사용자가 취소했습니다.")
                    break

                to_read = min(CHUNK_SIZE, read_size_bytes - read_total)
                rc, data = win32file.ReadFile(disk_handle, to_read)
                if not data:
                    break
                out_f.write(data)
                read_total += len(data)
                on_progress(read_total, read_size_bytes)
            else:
                on_done(True, "이미지 읽기가 완료되었습니다.")

        win32file.CloseHandle(disk_handle)

    except (OSError, pywintypes.error) as e:
        on_done(False, f"오류 발생: {e}")
