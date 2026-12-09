"""macOS backend."""

from __future__ import annotations

import plistlib
import time
from pathlib import Path

from cli_anything.claude_desktop.core.errors import CliError
from cli_anything.claude_desktop.plat.base import APP_NAME, PlatformBackend, run

BUNDLE_ID = "com.anthropic.claudefordesktop"


class MacOSBackend(PlatformBackend):
    name = "macos"
    display_name = "macOS"
    primary_modifier = "cmd"
    official_build_note = "Official universal build (Intel and Apple Silicon)."
    ui_permission_note = (
        "macOS: grant the terminal (or Python) Accessibility permission in System Settings > "
        "Privacy & Security > Accessibility; Screen Recording is needed only for screenshots."
    )

    def data_dir_candidates(self) -> list[Path]:
        return [self.home() / "Library" / "Application Support" / "Claude"]

    def logs_dir_candidates(self) -> list[Path]:
        return [self.home() / "Library" / "Logs" / "Claude"]

    def app_install_candidates(self) -> list[Path]:
        return [Path("/Applications/Claude.app"), self.home() / "Applications" / "Claude.app"]

    def app_version(self) -> str | None:
        app = self.app_path()
        if not app:
            return None
        try:
            with open(app / "Contents" / "Info.plist", "rb") as fh:
                return plistlib.load(fh).get("CFBundleShortVersionString")
        except OSError:
            return None

    def is_app_running(self) -> bool:
        return run(["pgrep", "-x", APP_NAME]).returncode == 0

    def launch_app(self) -> None:
        self.require_app()
        proc = run(["open", "-b", BUNDLE_ID])
        if proc.returncode != 0:
            raise CliError("launch_failed", f"Could not launch Claude Desktop: {proc.stderr.strip()}", os_name=self.name)

    def focus_app(self) -> None:
        self.launch_app()  # `open -b` activates a running app

    def open_url(self, url: str) -> None:
        proc = run(["open", url])
        if proc.returncode != 0:
            raise CliError("open_failed", f"Could not open {url}: {proc.stderr.strip()}", os_name=self.name)

    def open_path(self, path: Path) -> None:
        run(["open", str(path)])

    def reveal_path(self, path: Path) -> None:
        run(["open", "-R", str(path)])

    # ------------------------------------------------------- UI automation
    def ui_permission_status(self) -> dict:
        """Ask macOS whether this process is trusted for Accessibility (needed to send keys)."""
        try:
            import ctypes
            lib = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
            lib.AXIsProcessTrusted.restype = ctypes.c_bool
            granted = bool(lib.AXIsProcessTrusted())
        except Exception as exc:
            return {"granted": None, "detail": f"could not ask macOS ({type(exc).__name__})"}
        return {"granted": granted,
                "detail": "Accessibility permission granted" if granted else
                "Accessibility permission is NOT granted to the program running this command"}

    def frontmost_is_claude(self) -> bool | None:
        front = run(["lsappinfo", "front"])
        if front.returncode != 0 or not front.stdout.strip():
            return None
        info = run(["lsappinfo", "info", "-only", "bundleid", front.stdout.strip()])
        if info.returncode != 0 or "=" not in info.stdout:
            return None
        return BUNDLE_ID in info.stdout

    def focused_role(self) -> str | None:
        """Accessibility role of the element that has keyboard focus (for example AXTextArea), or None."""
        return self.focused_context().get("role")

    def focused_context(self) -> dict:
        """What has keyboard focus: {"role": ..., "page_url": ...}.

        page_urls lists the address of every web page the focused control sits in, innermost first
        (a control in a frame has several; an address macOS does not give is None). page_url is the
        outermost one. Claude's own interface and a page shown in its Browser pane are different
        pages, which is how the message box is told apart from a field in a web page.
        """
        out = {"role": None, "page_url": None, "page_urls": []}
        try:
            import ctypes
            ax = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
            cf = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
            vp = ctypes.c_void_p
            cf.CFStringCreateWithCString.restype = vp
            cf.CFStringCreateWithCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_uint32]
            cf.CFStringGetCString.restype = ctypes.c_bool
            cf.CFStringGetCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
            cf.CFGetTypeID.restype = ctypes.c_ulong
            cf.CFGetTypeID.argtypes = [vp]
            cf.CFStringGetTypeID.restype = ctypes.c_ulong
            cf.CFURLGetTypeID.restype = ctypes.c_ulong
            cf.CFURLGetString.restype = vp
            cf.CFURLGetString.argtypes = [vp]
            cf.CFRelease.argtypes = [vp]
            ax.AXUIElementCreateSystemWide.restype = vp
            ax.AXUIElementCopyAttributeValue.restype = ctypes.c_int32
            ax.AXUIElementCopyAttributeValue.argtypes = [vp, vp, ctypes.POINTER(vp)]
            utf8 = 0x08000100

            def attr(element, name):
                key = cf.CFStringCreateWithCString(None, name.encode(), utf8)
                value = vp()
                err = ax.AXUIElementCopyAttributeValue(element, key, ctypes.byref(value))
                cf.CFRelease(key)
                return value.value if err == 0 and value.value else None

            def text(ref):
                """Python text of a CFString or CFURL (not released here)."""
                if not ref:
                    return None
                kind = cf.CFGetTypeID(ref)
                if kind == cf.CFURLGetTypeID():
                    ref = cf.CFURLGetString(ref)
                elif kind != cf.CFStringGetTypeID():
                    return None
                buf = ctypes.create_string_buffer(4096)
                if ref and cf.CFStringGetCString(ref, buf, 4096, utf8):
                    return buf.value.decode("utf-8", "replace") or None
                return None

            def text_attr(element, name):
                ref = attr(element, name)
                try:
                    return text(ref)
                finally:
                    if ref:
                        cf.CFRelease(ref)

            system = ax.AXUIElementCreateSystemWide()
            if not system:
                return out
            element = attr(system, "AXFocusedUIElement")
            cf.CFRelease(system)
            if not element:
                return out
            out["role"] = text_attr(element, "AXRole")
            role = out["role"]
            for _ in range(200):  # walk to the top: a control can sit in nested pages (frames)
                if role == "AXWebArea":
                    out["page_urls"].append(text_attr(element, "AXURL"))
                parent = attr(element, "AXParent")
                cf.CFRelease(element)
                element = parent
                if not element:
                    break
                role = text_attr(element, "AXRole")
            if out["page_urls"]:
                out["page_url"] = out["page_urls"][-1]
            if element:
                cf.CFRelease(element)
        except Exception:
            pass
        return out

    _MODIFIERS = {"command": "kCGEventFlagMaskCommand", "shift": "kCGEventFlagMaskShift",
                  "option": "kCGEventFlagMaskAlternate", "alt": "kCGEventFlagMaskAlternate",
                  "ctrl": "kCGEventFlagMaskControl", "control": "kCGEventFlagMaskControl"}

    def send_keys(self, combo: str) -> None:
        """Post the key with its modifier flags set on the event itself.

        pyautogui.hotkey() presses modifiers as separate key events; on current macOS the
        modifier can be lost, so "cmd+v" arrives as a plain "v". Setting the flags on the
        key event is the reliable form. Falls back to pyautogui when Quartz is unavailable.
        """
        gui = self._pyautogui()
        try:
            import Quartz  # type: ignore
            from pyautogui._pyautogui_osx import keyboardMapping  # type: ignore
        except Exception:
            return super().send_keys(combo)
        keys = [self._KEY_NAMES.get(k, k) for k in combo.split("+")]
        flags, normal = 0, []
        for k in keys:
            if k in self._MODIFIERS:
                flags |= getattr(Quartz, self._MODIFIERS[k])
            else:
                normal.append(k)
        if not normal:
            return super().send_keys(combo)
        codes = []
        for k in normal:
            code = keyboardMapping.get(k)
            if code is None:
                raise CliError("unknown_key", f"No macOS key code for '{k}' in '{combo}'.", os_name=self.name)
            codes.append(code)
        try:
            gui.failSafeCheck()
            source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
            for code in codes:
                for is_down in (True, False):
                    event = Quartz.CGEventCreateKeyboardEvent(source, code, is_down)
                    Quartz.CGEventSetFlags(event, flags)
                    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
                    time.sleep(0.03)
        except CliError:
            raise
        except Exception as exc:
            raise self._ui_error(exc) from exc

    def _clipboard_commands(self):
        return [["pbcopy"]], [["pbpaste"]]
