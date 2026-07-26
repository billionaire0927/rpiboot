"""autoplay_suppressor.py

IQueryCancelAutoPlay COM 객체를 Running Object Table(ROT)에 등록하여 Windows
셸이 AutoPlay 대화상자를 띄우기 '전에' 취소시킨다. (README의 '방법 1')

autoplay_guard(감지 후 볼륨 잠금)와 달리, 팝업이 뜨기 전에 셸의 질의에
'AutoPlay 하지 마라(S_FALSE)'로 응답하므로 팝업 자체가 생성되지 않는다.

동작:
  - 전용 스레드에서 STA로 CoInitialize
  - IQueryCancelAutoPlay 구현 객체를 만들어 ROT에 "QueryCancelAutoPlay" 이름으로 등록
  - 셸이 미디어 삽입 시 이 객체의 AllowAutoPlay()를 호출 -> S_FALSE 반환으로 취소
  - STA 메시지 펌프를 돌려 셸의 크로스 프로세스 호출을 수신
  - stop() 시 ROT 등록 해제 후 CoUninitialize

주의: ext4 등 Windows가 못 읽는 파티션에 대한 "디스크를 포맷하시겠습니까"
프롬프트는 AutoPlay가 아니라 마운트 관리자에서 나오므로 이 방식으로 막히지
않는다(자동 마운트 비활성화가 별도로 필요).
"""
import ctypes
import threading
from ctypes import HRESULT, POINTER, byref, c_wchar_p
from ctypes.wintypes import DWORD, MSG

import comtypes
from comtypes import GUID, COMMETHOD, COMObject, IUnknown

ole32 = ctypes.oledll.ole32
user32 = ctypes.windll.user32

ROTFLAGS_REGISTRATIONKEEPSALIVE = 1
QS_ALLINPUT = 0x04FF
PM_REMOVE = 0x0001


class IQueryCancelAutoPlay(IUnknown):
    """셸이 AutoPlay 직전 호출하는 인터페이스.

    AllowAutoPlay 가 S_OK(0)을 반환하면 AutoPlay 진행, S_FALSE(1)을 반환하면
    취소된다.
    """
    _iid_ = GUID("{DDEFE873-6997-4e68-BE26-39B633ADBE12}")
    _methods_ = [
        COMMETHOD(
            [], HRESULT, "AllowAutoPlay",
            (["in"], c_wchar_p, "pszPath"),
            (["in"], DWORD, "dwContentType"),
            (["in"], c_wchar_p, "pszLabel"),
            (["in"], DWORD, "dwSerialNumber"),
        ),
    ]


class IMoniker(IUnknown):
    _iid_ = GUID("{0000000f-0000-0000-C000-000000000046}")


class IRunningObjectTable(IUnknown):
    _iid_ = GUID("{00000010-0000-0000-C000-000000000046}")
    # vtable 순서 유지: Register, Revoke 만 사용(나머지는 호출하지 않음)
    _methods_ = [
        COMMETHOD(
            [], HRESULT, "Register",
            (["in"], DWORD, "grfFlags"),
            (["in"], POINTER(IUnknown), "punkObject"),
            (["in"], POINTER(IMoniker), "pmkObjectName"),
            (["out"], POINTER(DWORD), "pdwRegister"),
        ),
        COMMETHOD(
            [], HRESULT, "Revoke",
            (["in"], DWORD, "dwRegister"),
        ),
    ]


class _QueryCancelAutoPlayImpl(COMObject):
    _com_interfaces_ = [IQueryCancelAutoPlay]

    def AllowAutoPlay(self, *args):
        # 항상 취소: S_FALSE(1). (this 포인터 전달 여부와 무관하게 동작하도록 *args)
        return 1


class AutoPlaySuppressor:
    """IQueryCancelAutoPlay 등록/해제를 관리한다. GUI를 막지 않도록 전용
    STA 스레드에서 동작한다."""

    def __init__(self):
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._registered = False

    def start(self, timeout: float = 3.0) -> bool:
        """등록 스레드를 시작하고 등록 성공 여부를 반환."""
        if self._thread and self._thread.is_alive():
            return self._registered
        self._stop.clear()
        self._ready.clear()
        self._registered = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=timeout)
        return self._registered

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    @property
    def registered(self) -> bool:
        return self._registered

    def _run(self) -> None:
        try:
            comtypes.CoInitialize()  # STA
        except Exception as e:
            print("[autoplay_suppressor] CoInitialize 실패:", e)
            self._ready.set()
            return

        rot = None
        dw_reg = None
        try:
            handler = _QueryCancelAutoPlayImpl()
            punk = handler.QueryInterface(IUnknown)

            ole32.GetRunningObjectTable.argtypes = [
                DWORD, POINTER(POINTER(IRunningObjectTable))
            ]
            ole32.CreateItemMoniker.argtypes = [
                c_wchar_p, c_wchar_p, POINTER(POINTER(IMoniker))
            ]

            rot = POINTER(IRunningObjectTable)()
            ole32.GetRunningObjectTable(0, byref(rot))

            pmk = POINTER(IMoniker)()
            ole32.CreateItemMoniker("", "QueryCancelAutoPlay", byref(pmk))

            dw_reg = rot.Register(ROTFLAGS_REGISTRATIONKEEPSALIVE, punk, pmk)
            self._registered = True
            print("[autoplay_suppressor] IQueryCancelAutoPlay 등록됨")
        except Exception as e:
            print("[autoplay_suppressor] 등록 실패:", e)
            self._ready.set()
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass
            return

        self._ready.set()

        # STA 메시지 펌프: 셸의 AllowAutoPlay 호출을 수신하려면 반드시 필요.
        msg = MSG()
        while not self._stop.is_set():
            user32.MsgWaitForMultipleObjects(0, None, False, 100, QS_ALLINPUT)
            while user32.PeekMessageW(byref(msg), 0, 0, 0, PM_REMOVE):
                user32.TranslateMessage(byref(msg))
                user32.DispatchMessageW(byref(msg))

        try:
            if rot is not None and dw_reg is not None:
                rot.Revoke(dw_reg)
                print("[autoplay_suppressor] 등록 해제됨")
        except Exception as e:
            print("[autoplay_suppressor] 해제 실패:", e)
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass
