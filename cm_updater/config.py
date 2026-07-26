"""
config.py
프로그램 설정(선택된 CM 모듈 타입, 마지막 이미지 경로 등)을 로컬 JSON 파일에 저장/로드.

rpiboot.exe는 사용자가 경로를 지정하지 않는다. setup.bat이 항상 아래
RPIBOOT_EXE 고정 위치에 빌드하며, 프로그램은 그 고정 경로만 참조한다.
"""
import json
import os
import sys

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".cm_updater")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")


def _resolve_rpiboot_dir() -> str:
    """rpiboot 런타임 폴더(rpiboot/)를 찾는다. 앱과 함께 번들되는 상대 경로.

    탐색 순서:
      - frozen(PyInstaller 등):
          1) sys._MEIPASS/rpiboot     (onefile: exe 안에 번들된 경우)
          2) <exe 폴더>/rpiboot        (onedir 또는 exe 옆 외부 폴더)
      - 일반 실행:
          <이 파일(cm_updater) 폴더>/rpiboot

    rpiboot.exe가 실제로 있는 첫 후보를 반환한다. 없으면 첫 후보를 반환해
    오류 메시지가 자연스러운 경로를 가리키게 한다.
    """
    candidates = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(os.path.join(meipass, "rpiboot"))
        candidates.append(os.path.join(os.path.dirname(sys.executable), "rpiboot"))
    else:
        candidates.append(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "rpiboot")
        )

    for c in candidates:
        if os.path.isfile(os.path.join(c, "rpiboot.exe")):
            return c
    return candidates[0]


# rpiboot.exe 상대(번들) 경로. 앱과 함께 배포된다.
RPIBOOT_DIR = _resolve_rpiboot_dir()
RPIBOOT_EXE = os.path.join(RPIBOOT_DIR, "rpiboot.exe")

DEFAULT_CONFIG = {
    "cm_module": "CM4",          # "CM3+" 또는 "CM4"
    "last_image_path": "",       # 마지막으로 사용한 이미지 파일 경로
    "last_target_disk": "",      # 마지막으로 선택한 대상 디스크 (PhysicalDriveN)
}


def load_config() -> dict:
    """설정 파일을 읽어온다. 없으면 기본값으로 생성."""
    if not os.path.exists(CONFIG_PATH):
        save_config(DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        merged = dict(DEFAULT_CONFIG)
        merged.update(data)
        return merged
    except (json.JSONDecodeError, OSError):
        return dict(DEFAULT_CONFIG)


def save_config(cfg: dict) -> None:
    """설정을 JSON 파일에 저장한다."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
