"""
main.py

CM3+/CM4 시스템 업데이트 통합 GUI 프로그램

흐름:
  1. GUI 실행 시 저장된 CM 모듈 선택값 로드 (CM3+ / CM4)
  2. "부팅 시작" 버튼 -> rpiboot 실행 -> CM 모듈이 USB 마스 스토리지로 부팅
  3. 백그라운드에서 새 이동식 드라이브 감지 -> 즉시 점유하여 AutoPlay 억제
  4. 점유된 드라이브가 나타나면 대상 물리 디스크 정보 표시
  5. 이미지 파일(.img/.iso 등) 선택 -> "기록" 버튼으로 raw 쓰기 (Win32DiskImager 방식)

필요 패키지:
  pip install pywin32 wmi
"""
import ctypes
import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import config
import disk_imager
import rpiboot_wrapper
from autoplay_guard import DriveWatcher
from autoplay_suppressor import AutoPlaySuppressor


def is_admin() -> bool:
    """현재 프로세스가 관리자 권한인지 확인."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    r"""UAC를 띄워 자기 자신을 관리자 권한으로 다시 실행한다.

    물리 디스크 raw 쓰기(\\.\PhysicalDriveN)와 볼륨 잠금에는 관리자 권한이
    필수다. 성공적으로 elevated 프로세스를 띄웠으면 True(호출자는 종료해야
    함), 사용자가 UAC를 취소하는 등 실패하면 False를 반환한다.
    """
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, ""
    else:
        # python.exe로 이 스크립트를 다시 실행
        exe = sys.executable
        params = " ".join(f'"{a}"' for a in sys.argv)
    try:
        # ShellExecuteW: 반환값 > 32 이면 성공
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", exe, params, None, 1
        )
        return ret > 32
    except Exception:
        return False


class CMUpdaterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("CM 모듈 시스템 업데이터")
        self.root.geometry("640x520")

        self.cfg = config.load_config()

        self.drive_watcher: DriveWatcher | None = None
        self.watcher_thread: threading.Thread | None = None
        self.cancel_flag = threading.Event()
        self.selected_image_path = tk.StringVar(value=self.cfg.get("last_image_path", ""))
        self.selected_disk = None  # disk_imager.DiskInfo

        # AutoPlay 팝업 억제: 앱이 떠 있는 동안 IQueryCancelAutoPlay를 등록해
        # 셸이 팝업을 띄우기 전에 취소시킨다.
        self.autoplay_suppressor = AutoPlaySuppressor()
        self.autoplay_suppressor.start()

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_close(self):
        # 종료 시 AutoPlay 억제/감시 스레드 정리
        try:
            self.autoplay_suppressor.stop()
        except Exception:
            pass
        if self.drive_watcher:
            self.drive_watcher.stop()
        self.root.destroy()

    # ---------------------------------------------------------------- UI 구성
    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        # 1) CM 모듈 선택 + rpiboot 경로
        frame_top = ttk.LabelFrame(self.root, text="1. 장비 및 rpiboot 설정")
        frame_top.pack(fill="x", **pad)

        ttk.Label(frame_top, text="CM 모듈:").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        self.cm_module_var = tk.StringVar(value=self.cfg.get("cm_module", "CM4"))
        cm_combo = ttk.Combobox(
            frame_top, textvariable=self.cm_module_var,
            values=["CM3+", "CM4"], state="readonly", width=10
        )
        cm_combo.grid(row=0, column=1, sticky="w", padx=6, pady=4)
        cm_combo.bind("<<ComboboxSelected>>", lambda e: self._save_cm_module())

        ttk.Label(frame_top, text="rpiboot.exe:").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        exists = os.path.isfile(config.RPIBOOT_EXE)
        status = "설치됨" if exists else "없음 - setup.bat을 먼저 실행하세요"
        color = "green" if exists else "red"
        self.lbl_rpiboot_status = ttk.Label(
            frame_top, text=f"{status}\n{config.RPIBOOT_EXE}", foreground=color, justify="left"
        )
        self.lbl_rpiboot_status.grid(row=1, column=1, columnspan=2, sticky="w", padx=6, pady=4)

        # 2) 부팅 실행
        frame_boot = ttk.LabelFrame(self.root, text="2. USB 부팅 실행")
        frame_boot.pack(fill="x", **pad)

        self.btn_boot = ttk.Button(frame_boot, text="RPIBOOT 시작", command=self._start_boot)
        self.btn_boot.pack(side="left", padx=6, pady=6)

        self.lbl_boot_status = ttk.Label(frame_boot, text="대기 중")
        self.lbl_boot_status.pack(side="left", padx=6)

        # 부팅 로그
        self.txt_log = tk.Text(self.root, height=8, state="disabled")
        self.txt_log.pack(fill="both", expand=False, padx=10, pady=4)

        # 3) 감지된 디스크 / 이미지 기록
        frame_disk = ttk.LabelFrame(self.root, text="3. 이동식 디스크 및 이미지 기록")
        frame_disk.pack(fill="x", **pad)

        self.lbl_disk_info = ttk.Label(frame_disk, text="감지된 디스크 없음")
        self.lbl_disk_info.grid(row=0, column=0, columnspan=3, sticky="w", padx=6, pady=4)

        ttk.Label(frame_disk, text="이미지 파일:").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        ttk.Entry(frame_disk, textvariable=self.selected_image_path, width=40).grid(
            row=1, column=1, sticky="w", padx=6, pady=4
        )
        ttk.Button(frame_disk, text="선택...", command=self._browse_image).grid(
            row=1, column=2, sticky="w", padx=6, pady=4
        )

        self.btn_write = ttk.Button(
            frame_disk, text="이미지 기록 시작", command=self._start_write, state="disabled"
        )
        self.btn_write.grid(row=2, column=0, padx=6, pady=6, sticky="w")

        self.progress = ttk.Progressbar(frame_disk, length=400, mode="determinate")
        self.progress.grid(row=2, column=1, columnspan=2, padx=6, pady=6, sticky="w")

        self.lbl_write_status = ttk.Label(self.root, text="")
        self.lbl_write_status.pack(fill="x", padx=10)

    # ------------------------------------------------------------ 설정 저장
    def _save_cm_module(self):
        self.cfg["cm_module"] = self.cm_module_var.get()
        config.save_config(self.cfg)

    def _browse_image(self):
        path = filedialog.askopenfilename(
            title="기록할 이미지 파일 선택",
            filetypes=[("이미지 파일", "*.img *.iso *.bin"), ("모든 파일", "*.*")],
        )
        if path:
            self.selected_image_path.set(path)
            self.cfg["last_image_path"] = path
            config.save_config(self.cfg)

    # --------------------------------------------------------------- 로그
    def _log(self, msg: str):
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", msg + "\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    # ------------------------------------------------------------ 부팅 실행
    def _start_boot(self):
        rpiboot_path = config.RPIBOOT_EXE
        if not os.path.isfile(rpiboot_path):
            messagebox.showwarning(
                "경고",
                "rpiboot.exe가 없습니다.\n"
                "저장소 루트에서 setup.bat을 먼저 실행해 빌드하세요.\n\n"
                f"기대 위치: {rpiboot_path}",
            )
            return

        self.btn_boot.configure(state="disabled")
        self.lbl_boot_status.configure(text="부팅 중...")
        self._log(f"[{self.cm_module_var.get()}] RPIBOOT 시작")

        runner = rpiboot_wrapper.RpibootRunner(rpiboot_path, self.cm_module_var.get())

        def worker():
            runner.run(
                on_output=lambda line: self.root.after(0, self._log, line),
                on_done=lambda result: self.root.after(0, self._on_boot_done, result),
            )

        threading.Thread(target=worker, daemon=True).start()

        # 부팅과 동시에 이동식 드라이브 감시 시작 (AutoPlay 억제)
        self._start_drive_watch()

    def _on_boot_done(self, result: rpiboot_wrapper.BootResult):
        self.btn_boot.configure(state="normal")
        self.lbl_boot_status.configure(text=result.message)
        self._log(result.message)
        if not result.success:
            messagebox.showerror("부팅 실패", result.message)

    # ---------------------------------------------------- 드라이브 감시
    def _start_drive_watch(self):
        if self.watcher_thread and self.watcher_thread.is_alive():
            return  # 이미 감시 중

        self.drive_watcher = DriveWatcher(poll_interval=0.3)

        def on_new_drive(letter: str):
            # AutoPlay 억제는 AutoPlaySuppressor가 담당하므로 여기선 감지만 한다.
            self.root.after(0, self._log, f"새 이동식 드라이브 감지: {letter}")
            self.root.after(0, self._refresh_disk_info, letter)

        self.watcher_thread = threading.Thread(
            target=self.drive_watcher.start, args=(on_new_drive,), daemon=True
        )
        self.watcher_thread.start()

    def _refresh_disk_info(self, letter: str | None = None):
        """감지된 이동식 드라이브를 물리 디스크 정보와 매칭해 표시.

        점유(AutoPlay 억제)는 부가 기능이므로 실패해도 진행할 수 있어야 한다.
        따라서 점유 성공 여부와 무관하게 '감지된' 드라이브를 기준으로 삼는다.
        """
        if not letter and self.drive_watcher:
            letter = (
                self.drive_watcher.detected_drive_letter
                or self.drive_watcher.held_drive_letter
            )
        if not letter:
            return

        disks = disk_imager.list_physical_disks()
        matched = None
        for d in disks:
            if letter in d.drive_letters:
                matched = d
                break

        if matched:
            self.selected_disk = matched
            size_gb = matched.size_bytes / (1024 ** 3)
            self.lbl_disk_info.configure(
                text=f"대상 디스크: {matched.physical_drive} | {matched.model} | {size_gb:.1f} GB"
            )
            self.btn_write.configure(state="normal")
        else:
            self.lbl_disk_info.configure(text=f"드라이브 {letter} 감지됨 (물리 디스크 매칭 대기 중)")

    # ------------------------------------------------------------ 이미지 기록
    def _start_write(self):
        if not self.selected_disk:
            messagebox.showwarning("경고", "대상 디스크가 아직 감지되지 않았습니다.")
            return

        image_path = self.selected_image_path.get().strip()
        if not image_path:
            messagebox.showwarning("경고", "기록할 이미지 파일을 선택하세요.")
            return

        confirm = messagebox.askyesno(
            "확인",
            f"{self.selected_disk.physical_drive} ({self.selected_disk.model}, "
            f"{self.selected_disk.size_bytes / (1024**3):.1f} GB) 에\n"
            f"'{image_path}' 이미지를 기록합니다.\n\n"
            "이 작업은 되돌릴 수 없으며 대상 디스크의 기존 데이터가 모두 삭제됩니다.\n"
            "계속하시겠습니까?",
        )
        if not confirm:
            return

        # 점유해뒀던 볼륨 핸들 해제 (raw 쓰기는 disk_imager가 자체적으로 락/언마운트 처리)
        if self.drive_watcher:
            self.drive_watcher.release()

        self.btn_write.configure(state="disabled")
        self.cancel_flag.clear()

        def on_progress(written, total):
            pct = int(written / total * 100) if total else 0
            self.root.after(0, self._update_progress, pct, written, total)

        def on_done(success, message):
            self.root.after(0, self._on_write_done, success, message)

        threading.Thread(
            target=disk_imager.write_image_to_disk,
            args=(image_path, self.selected_disk, on_progress, on_done, self.cancel_flag),
            daemon=True,
        ).start()

    def _update_progress(self, pct, written, total):
        self.progress["value"] = pct
        self.lbl_write_status.configure(
            text=f"기록 중... {written // (1024*1024)}MB / {total // (1024*1024)}MB ({pct}%)"
        )

    def _on_write_done(self, success, message):
        self.btn_write.configure(state="normal")
        if success:
            self.progress["value"] = 100
            self.lbl_write_status.configure(text=f"✅ {message}")
            self._log(f"[완료] {message}")
            messagebox.showinfo("완료!", f"이미지 기록이 완료되었습니다!\n\n{message}")
        else:
            self.lbl_write_status.configure(text=f"❌ {message}")
            self._log(f"[실패] {message}")
            messagebox.showerror("실패", message)


def main():
    # 관리자 권한이 아니면 UAC로 재실행 시도 (raw 디스크 쓰기에 필수).
    if not is_admin():
        if relaunch_as_admin():
            return  # elevated 프로세스가 이어받음. 현재(비권한) 프로세스는 종료.
        # UAC 취소 등으로 승격 실패: 경고만 하고 계속 실행(부팅/감지는 가능,
        # 이미지 기록 단계에서 '액세스 거부'가 날 수 있음).
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning(
            "관리자 권한 필요",
            "관리자 권한으로 실행되지 않았습니다.\n"
            "부팅과 디스크 감지는 가능하지만, 이미지 기록 단계에서\n"
            "'액세스가 거부되었습니다' 오류가 발생할 수 있습니다.\n\n"
            "확실히 하려면 프로그램을 관리자 권한으로 다시 실행하세요.",
        )
        root.destroy()

    root = tk.Tk()
    app = CMUpdaterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
