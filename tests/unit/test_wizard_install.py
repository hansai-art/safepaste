"""Ollama 安裝精靈跨平台邏輯測試。

不實際下載、不實際安裝、不啟動真的 process。全部用 monkeypatch 模擬三平台
（Darwin / Windows / Linux）驗證程式碼路徑正確。

Windows 分支沒有實機可測，這裡驗證的是「呼叫參數/回傳值/狀態轉移正確」，
不代表在真的 Windows 上跑過。詳見 docs/install.windows.md 的未驗證聲明。
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from safepaste.wizard import ollama_install, sysinfo
from safepaste.wizard.machine import WizardMachine, WizardState

# ---------------------------------------------------------------------------
# install() 平台分派
# ---------------------------------------------------------------------------


class TestInstallDispatch:
    def test_darwin_dispatches_to_install_macos(self, monkeypatch, tmp_path):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Darwin")
        called: dict[str, object] = {}

        def fake_install_macos(progress, dest_dir=None):
            called["progress"] = progress
            called["dest_dir"] = dest_dir
            return tmp_path / "Ollama.app"

        monkeypatch.setattr(ollama_install, "install_macos", fake_install_macos)

        result = ollama_install.install(lambda frac, msg: None)

        assert result == tmp_path / "Ollama.app"
        assert "progress" in called

    def test_windows_dispatches_to_install_windows(self, monkeypatch, tmp_path):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Windows")
        called: dict[str, object] = {}

        def fake_install_windows(progress, dest_dir=None):
            called["called"] = True
            return tmp_path / "OllamaSetup.exe"

        monkeypatch.setattr(ollama_install, "install_windows", fake_install_windows)

        result = ollama_install.install(lambda frac, msg: None)

        assert result == tmp_path / "OllamaSetup.exe"
        assert called["called"] is True

    def test_linux_gives_clear_error_not_crash(self, monkeypatch):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Linux")

        with pytest.raises(ollama_install.OllamaInstallError) as exc_info:
            ollama_install.install(lambda frac, msg: None)

        assert ollama_install.LINUX_INSTALL_CMD in str(exc_info.value)

    def test_install_macos_rejects_wrong_platform(self, monkeypatch):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Windows")
        with pytest.raises(ollama_install.OllamaInstallError):
            ollama_install.install_macos(lambda frac, msg: None)

    def test_install_windows_rejects_wrong_platform(self, monkeypatch):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Darwin")
        with pytest.raises(ollama_install.OllamaInstallError):
            ollama_install.install_windows(lambda frac, msg: None)


# ---------------------------------------------------------------------------
# find_ollama_binary() Windows 路徑
# ---------------------------------------------------------------------------


class TestFindOllamaBinaryWindows:
    def _isolate_real_filesystem(self, monkeypatch, tmp_path) -> None:
        """真實開發機（如 Hans 的 Mac）可能真的裝了 Ollama（/opt/homebrew/bin/ollama），
        會讓 find_ollama_binary() 的 macOS 候選路徑先命中，蓋掉我們想測的 Windows
        候選路徑。把 Path.exists 收斂成「只有 tmp_path 底下才問真的檔案系統，其他一律
        當作不存在」，讓測試不受本機真實安裝狀態影響。
        """
        real_exists = Path.exists

        def fake_exists(self: Path) -> bool:
            if str(self).startswith(str(tmp_path)):
                return real_exists(self)
            return False

        monkeypatch.setattr(Path, "exists", fake_exists)

    def test_finds_via_local_appdata(self, monkeypatch, tmp_path):
        monkeypatch.setattr(ollama_install.shutil, "which", lambda name: None)
        self._isolate_real_filesystem(monkeypatch, tmp_path)
        local_appdata = tmp_path / "LocalAppData"
        exe_dir = local_appdata / "Programs" / "Ollama"
        exe_dir.mkdir(parents=True)
        exe_path = exe_dir / "ollama.exe"
        exe_path.write_text("fake")

        monkeypatch.setenv("LOCALAPPDATA", str(local_appdata))
        monkeypatch.delenv("ProgramFiles", raising=False)

        found = ollama_install.find_ollama_binary()

        assert found == exe_path

    def test_finds_via_program_files(self, monkeypatch, tmp_path):
        monkeypatch.setattr(ollama_install.shutil, "which", lambda name: None)
        self._isolate_real_filesystem(monkeypatch, tmp_path)
        program_files = tmp_path / "Program Files"
        exe_dir = program_files / "Ollama"
        exe_dir.mkdir(parents=True)
        exe_path = exe_dir / "ollama.exe"
        exe_path.write_text("fake")

        monkeypatch.delenv("LOCALAPPDATA", raising=False)
        monkeypatch.setenv("ProgramFiles", str(program_files))

        found = ollama_install.find_ollama_binary()

        assert found == exe_path

    def test_returns_none_when_nothing_found(self, monkeypatch, tmp_path):
        monkeypatch.setattr(ollama_install.shutil, "which", lambda name: None)
        self._isolate_real_filesystem(monkeypatch, tmp_path)
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "nope"))
        monkeypatch.setenv("ProgramFiles", str(tmp_path / "also-nope"))

        assert ollama_install.find_ollama_binary() is None

    def test_which_still_wins_first(self, monkeypatch, tmp_path):
        fake_which = tmp_path / "ollama"
        monkeypatch.setattr(ollama_install.shutil, "which", lambda name: str(fake_which))

        assert ollama_install.find_ollama_binary() == fake_which


# ---------------------------------------------------------------------------
# manual_instructions() 三平台
# ---------------------------------------------------------------------------


class TestManualInstructions:
    def test_windows(self, monkeypatch):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Windows")
        info = ollama_install.manual_instructions()
        assert info["url"] == ollama_install.WINDOWS_DOWNLOAD_PAGE
        assert "OllamaSetup.exe" in info["hint"]

    def test_darwin(self, monkeypatch):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Darwin")
        info = ollama_install.manual_instructions()
        assert info["url"] == "https://ollama.com/download"
        assert "應用程式" in info["hint"]

    def test_linux(self, monkeypatch):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Linux")
        info = ollama_install.manual_instructions()
        assert info["url"] == ollama_install.LINUX_DOWNLOAD_PAGE
        assert ollama_install.LINUX_INSTALL_CMD in info["hint"]


# ---------------------------------------------------------------------------
# start_server() Windows 分支
# ---------------------------------------------------------------------------


class TestStartServerWindows:
    def test_uses_popen_with_create_no_window_flag(self, monkeypatch, tmp_path):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Windows")
        monkeypatch.setattr(ollama_install, "find_ollama_binary", lambda: tmp_path / "ollama.exe")
        monkeypatch.setattr(ollama_install.time, "sleep", lambda _seconds: None)

        # 假的 CREATE_NO_WINDOW（真的只在 Windows subprocess module 上才有）。
        monkeypatch.setattr(ollama_install.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)

        is_running_calls = {"count": 0}

        def fake_is_running(host: str = "http://127.0.0.1:11434") -> bool:
            is_running_calls["count"] += 1
            # 第一次呼叫（啟動前檢查）回 False，之後回 True（服務已就緒）。
            return is_running_calls["count"] > 1

        monkeypatch.setattr(ollama_install, "is_running", fake_is_running)

        popen_calls: list[dict[str, object]] = []

        class FakePopen:
            def __init__(self, args, **kwargs):
                popen_calls.append({"args": args, "kwargs": kwargs})

        monkeypatch.setattr(ollama_install.subprocess, "Popen", FakePopen)

        result = ollama_install.start_server(lambda frac, msg: None, timeout=5.0)

        assert result is True
        assert len(popen_calls) == 1
        args = popen_calls[0]["args"]
        assert args == [str(tmp_path / "ollama.exe"), "serve"]
        kwargs = popen_calls[0]["kwargs"]
        assert kwargs["creationflags"] == 0x08000000
        assert "start_new_session" not in kwargs

    def test_darwin_still_uses_start_new_session_not_creationflags(self, monkeypatch, tmp_path):
        monkeypatch.setattr(ollama_install.platform, "system", lambda: "Darwin")
        monkeypatch.setattr(ollama_install, "find_ollama_binary", lambda: tmp_path / "ollama")
        monkeypatch.setattr(ollama_install.time, "sleep", lambda _seconds: None)

        is_running_calls = {"count": 0}

        def fake_is_running(host: str = "http://127.0.0.1:11434") -> bool:
            is_running_calls["count"] += 1
            return is_running_calls["count"] > 1

        monkeypatch.setattr(ollama_install, "is_running", fake_is_running)

        popen_calls: list[dict[str, object]] = []

        class FakePopen:
            def __init__(self, args, **kwargs):
                popen_calls.append({"args": args, "kwargs": kwargs})

        monkeypatch.setattr(ollama_install.subprocess, "Popen", FakePopen)

        result = ollama_install.start_server(lambda frac, msg: None, timeout=5.0)

        assert result is True
        kwargs = popen_calls[0]["kwargs"]
        assert kwargs["start_new_session"] is True
        assert "creationflags" not in kwargs


# ---------------------------------------------------------------------------
# sysinfo.total_ram_gb() 三平台
# ---------------------------------------------------------------------------


class TestTotalRamGb:
    def test_darwin_uses_sysctl(self, monkeypatch):
        monkeypatch.setattr(sysinfo.platform, "system", lambda: "Darwin")

        class FakeCompleted:
            returncode = 0
            stdout = str(16 * 1024**3)

        monkeypatch.setattr(sysinfo.subprocess, "run", lambda *a, **k: FakeCompleted())

        assert sysinfo.total_ram_gb() == 16

    def test_windows_uses_ctypes_global_memory_status(self, monkeypatch):
        monkeypatch.setattr(sysinfo.platform, "system", lambda: "Windows")

        class FakeKernel32:
            def GlobalMemoryStatusEx(self, ptr) -> int:
                ptr.contents.ullTotalPhys = 32 * 1024**3
                return 1

        class FakeWindll:
            kernel32 = FakeKernel32()

        monkeypatch.setattr(sysinfo.ctypes, "windll", FakeWindll(), raising=False)

        assert sysinfo.total_ram_gb() == 32

    def test_windows_falls_back_to_zero_on_error(self, monkeypatch):
        monkeypatch.setattr(sysinfo.platform, "system", lambda: "Windows")

        class BrokenWindll:
            kernel32 = None  # AttributeError 當呼叫 .GlobalMemoryStatusEx 時

        monkeypatch.setattr(sysinfo.ctypes, "windll", BrokenWindll(), raising=False)

        assert sysinfo.total_ram_gb() == 0

    def test_linux_falls_back_to_os_sysconf(self, monkeypatch):
        monkeypatch.setattr(sysinfo.platform, "system", lambda: "Linux")

        import os

        monkeypatch.setattr(
            os,
            "sysconf",
            lambda name: (8 * 1024**3) if name == "SC_PHYS_PAGES" else 1,
        )

        assert sysinfo.total_ram_gb() >= 0  # 不拋例外即可，實際數字依 sysconf 假值換算

    def test_no_platform_ever_raises(self, monkeypatch):
        """三平台都不能讓 total_ram_gb() 拋例外（呼叫端 system_report() 沒包 try/except）。"""
        for system_name in ("Darwin", "Windows", "Linux", "Something-Else"):
            monkeypatch.setattr(sysinfo.platform, "system", lambda name=system_name: name)
            # 不 mock 底層呼叫，模擬「這台機器沒有對應工具」的最壞情況也不該拋例外。
            result = sysinfo.total_ram_gb()
            assert isinstance(result, int)


# ---------------------------------------------------------------------------
# 真的 ctypes.pointer 往返（不 mock，驗證 struct 定義本身正確）
# ---------------------------------------------------------------------------


def test_memory_status_ex_struct_roundtrip():
    stat = sysinfo._MemoryStatusEx()
    stat.dwLength = ctypes.sizeof(sysinfo._MemoryStatusEx)
    ptr = ctypes.pointer(stat)
    ptr.contents.ullTotalPhys = 12345
    assert stat.ullTotalPhys == 12345


# ---------------------------------------------------------------------------
# WizardMachine._do_ollama_install：Windows 互動安裝分支
# ---------------------------------------------------------------------------


class TestMachineOllamaInstallWindows:
    def _make_machine(self, tmp_path) -> WizardMachine:
        machine = WizardMachine(state_path=tmp_path / "wizard-state.json")

        # 讓 _background 同步執行，測試才能確定性地檢查結果（不用等背景執行緒），
        # 但複製原本 try/except/finally 的錯誤處理語意，不然例外行為跟正式程式碼不同。
        def sync_background(fn):
            machine._busy = True
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 - 比照 machine.py 原本的寫法
                machine._error = str(exc)
            finally:
                machine._busy = False

        machine._background = sync_background  # type: ignore[method-assign]
        return machine

    def test_windows_install_stays_in_ollama_install_state(self, monkeypatch, tmp_path):
        from safepaste.wizard import machine as machine_module

        monkeypatch.setattr(machine_module.platform, "system", lambda: "Windows")
        monkeypatch.setattr(
            machine_module.ollama_install,
            "install",
            lambda progress: tmp_path / "OllamaSetup.exe",
        )

        m = self._make_machine(tmp_path)
        m.state = WizardState.OLLAMA_INSTALL

        m.advance("install", {})

        assert m.state == WizardState.OLLAMA_INSTALL
        assert m.message == ollama_install.WINDOWS_INSTALL_LAUNCHED_MSG
        assert m.progress == 1.0

    def test_windows_install_failure_falls_back_to_manual(self, monkeypatch, tmp_path):
        from safepaste.wizard import machine as machine_module

        monkeypatch.setattr(machine_module.platform, "system", lambda: "Windows")

        def fake_install(progress):
            raise ollama_install.OllamaInstallError("下載失敗：模擬網路錯誤")

        monkeypatch.setattr(machine_module.ollama_install, "install", fake_install)

        m = self._make_machine(tmp_path)
        m.state = WizardState.OLLAMA_INSTALL

        status = m.advance("install", {})

        assert "自動安裝失敗" in status["message"]
        assert status["detail"]["url"] == ollama_install.WINDOWS_DOWNLOAD_PAGE

    def test_darwin_install_still_advances_to_ollama_start(self, monkeypatch, tmp_path):
        from safepaste.wizard import machine as machine_module

        monkeypatch.setattr(machine_module.platform, "system", lambda: "Darwin")
        monkeypatch.setattr(
            machine_module.ollama_install,
            "install",
            lambda progress: tmp_path / "Ollama.app",
        )

        m = self._make_machine(tmp_path)
        m.state = WizardState.OLLAMA_INSTALL

        m.advance("install", {})

        assert m.state == WizardState.OLLAMA_START
