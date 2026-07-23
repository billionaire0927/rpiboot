"""
config.py
프로그램 설정(선택된 CM 모듈 타입, 마지막 이미지 경로 등)을 로컬 JSON 파일에 저장/로드.
"""
import json
import os

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".cm_updater")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

DEFAULT_CONFIG = {
    "cm_module": "CM4",          # "CM3+" 또는 "CM4"
    "rpiboot_path": "",          # rpiboot.exe 경로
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
