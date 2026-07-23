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
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import config
import disk_imager
import rpiboot_wrapper
from autoplay_guard import DriveWatcher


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

        self._build_ui()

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

        ttk.Label(frame_top, text="rpiboot.exe 경로:").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        self.rpiboot_path_var = tk.StringVar(value=self.cfg.get("rpiboot_path", ""))
        ttk.Entry(frame_top, textvariable=self.rpiboot_path_var, width=45).grid(
            row=1, column=1, sticky="w", padx=6, pady=4
        )
        ttk.Button(frame_top, text="찾기...", command=self._browse_rpiboot).grid(
            row=1, column=2, sticky="w", padx=6, pady=4
        )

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

    def _browse_rpiboot(self):
        path = filedialog.askopenfilename(
            title="rpiboot.exe 선택", filetypes=[("실행 파일", "*.exe")]
        )
        if path:
            self.rpiboot_path_var.set(path)
            self.cfg["rpiboot_path"] = path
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
        rpiboot_path = self.rpiboot_path_var.get().strip()
        if not rpiboot_path:
            messagebox.showwarning("경고", "rpiboot.exe 경로를 먼저 지정하세요.")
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

    # ---------------------------------------------------- 드라이브 감시/점유
    def _start_drive_watch(self):
        if self.watcher_thread and self.watcher_thread.is_alive():
            return  # 이미 감시 중

        self.drive_watcher = DriveWatcher(poll_interval=0.3)

        def on_new_drive(letter: str):
            self.root.after(0, self._log, f"새 이동식 드라이브 감지 및 점유: {letter}")
            self.root.after(0, self._refresh_disk_info)

        self.watcher_thread = threading.Thread(
            target=self.drive_watcher.start, args=(on_new_drive,), daemon=True
        )
        self.watcher_thread.start()

    def _refresh_disk_info(self):
        """DriveWatcher가 점유한 드라이브를 물리 디스크 정보와 매칭해 표시."""
        letter = self.drive_watcher.held_drive_letter if self.drive_watcher else None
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
            self.lbl_disk_info.configure(text=f"드라이브 {letter} 점유됨 (물리 디스크 매칭 대기 중)")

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
        self.lbl_write_status.configure(text=message)
        if success:
            messagebox.showinfo("완료", message)
        else:
            messagebox.showerror("실패", message)


def main():
    root = tk.Tk()
    app = CMUpdaterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
