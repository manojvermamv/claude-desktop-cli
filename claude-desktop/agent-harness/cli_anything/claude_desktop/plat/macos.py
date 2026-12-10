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
        # -a: also match our own ancestors (this command is often started from inside the app)
        return run(["pgrep", "-a", "-x", APP_NAME]).returncode == 0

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

    def _ax(self):
        """ctypes bindings for the Accessibility API, built once."""
        if getattr(self, "_ax_cache", None):
            return self._ax_cache
        import ctypes
        ax = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        cf = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        vp = ctypes.c_void_p
        cf.CFStringCreateWithCString.restype = vp
        cf.CFStringCreateWithCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_uint32]
        cf.CFStringGetLength.restype = ctypes.c_long
        cf.CFStringGetLength.argtypes = [vp]
        cf.CFStringGetCString.restype = ctypes.c_bool
        cf.CFStringGetCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        cf.CFGetTypeID.restype = ctypes.c_ulong
        cf.CFGetTypeID.argtypes = [vp]
        for name in ("CFStringGetTypeID", "CFURLGetTypeID", "CFArrayGetTypeID", "CFBooleanGetTypeID", "CFNumberGetTypeID"):
            getattr(cf, name).restype = ctypes.c_ulong
        cf.CFURLGetString.restype = vp
        cf.CFURLGetString.argtypes = [vp]
        cf.CFArrayGetCount.restype = ctypes.c_long
        cf.CFArrayGetCount.argtypes = [vp]
        cf.CFArrayGetValueAtIndex.restype = vp
        cf.CFArrayGetValueAtIndex.argtypes = [vp, ctypes.c_long]
        cf.CFBooleanGetValue.restype = ctypes.c_bool
        cf.CFBooleanGetValue.argtypes = [vp]
        cf.CFNumberGetValue.restype = ctypes.c_bool
        cf.CFNumberGetValue.argtypes = [vp, ctypes.c_long, ctypes.c_void_p]
        cf.CFRelease.argtypes = [vp]
        ax.AXUIElementCreateSystemWide.restype = vp
        ax.AXUIElementCreateApplication.restype = vp
        ax.AXUIElementCreateApplication.argtypes = [ctypes.c_int32]
        ax.AXUIElementCopyAttributeValue.restype = ctypes.c_int32
        ax.AXUIElementCopyAttributeValue.argtypes = [vp, vp, ctypes.POINTER(vp)]
        utf8 = 0x08000100
        keys: dict = {}

        def attr(element, name):
            """Copied attribute value (the caller releases it), or None."""
            key = keys.get(name)
            if key is None:
                key = keys[name] = cf.CFStringCreateWithCString(None, name.encode(), utf8)
            value = vp()
            err = ax.AXUIElementCopyAttributeValue(element, key, ctypes.byref(value))
            return value.value if err == 0 and value.value else None

        def plain(ref, limit=200000):
            """Python value of a CFString, CFURL, CFBoolean or CFNumber (not released here)."""
            if not ref:
                return None
            kind = cf.CFGetTypeID(ref)
            if kind == cf.CFBooleanGetTypeID():
                return bool(cf.CFBooleanGetValue(ref))
            if kind == cf.CFNumberGetTypeID():
                num = ctypes.c_double()
                return num.value if cf.CFNumberGetValue(ref, 13, ctypes.byref(num)) else None  # 13 = double
            if kind == cf.CFURLGetTypeID():
                ref = cf.CFURLGetString(ref)
            elif kind != cf.CFStringGetTypeID():
                return None
            if not ref:
                return None
            size = min(limit, cf.CFStringGetLength(ref) * 4 + 1)
            buf = ctypes.create_string_buffer(size)
            if cf.CFStringGetCString(ref, buf, size, utf8):
                return buf.value.decode("utf-8", "replace")
            return None

        def value_of(element, name, limit=200000):
            ref = attr(element, name)
            try:
                return plain(ref, limit)
            finally:
                if ref:
                    cf.CFRelease(ref)

        def children(element):
            """(array ref to release later, [child refs]) - the children live as long as the array."""
            arr = attr(element, "AXChildren")
            if not arr or cf.CFGetTypeID(arr) != cf.CFArrayGetTypeID():
                if arr:
                    cf.CFRelease(arr)
                return None, []
            return arr, [cf.CFArrayGetValueAtIndex(arr, i) for i in range(cf.CFArrayGetCount(arr))]

        self._ax_cache = {"ax": ax, "cf": cf, "attr": attr, "value_of": value_of, "children": children}
        return self._ax_cache

    def focused_context(self) -> dict:
        """What has keyboard focus: {"role", "page_url", "page_urls", "value"}.

        page_urls lists the address of every web page the focused control sits in, innermost first
        (a control in a frame has several; an address macOS does not give is None). page_url is the
        outermost one. Claude's own interface and a page shown in its Browser pane are different
        pages, which is how the message box is told apart from a field in a web page.
        value is the text in the focused control (None when macOS does not give one).
        """
        out = {"role": None, "page_url": None, "page_urls": [], "value": None}
        try:
            h = self._ax()
            ax, cf, attr, value_of = h["ax"], h["cf"], h["attr"], h["value_of"]
            system = ax.AXUIElementCreateSystemWide()
            if not system:
                return out
            element = attr(system, "AXFocusedUIElement")
            cf.CFRelease(system)
            if not element:  # the system-wide lookup can come back empty; ask the app itself
                pid = self._claude_pid()
                app = ax.AXUIElementCreateApplication(pid) if pid else None
                if app:
                    element = attr(app, "AXFocusedUIElement")
                    cf.CFRelease(app)
            if not element:
                return out
            out["role"] = value_of(element, "AXRole") or None
            value = value_of(element, "AXValue")
            out["value"] = value if isinstance(value, str) else None
            role = out["role"]
            for _ in range(200):  # walk to the top: a control can sit in nested pages (frames)
                if role == "AXWebArea":
                    out["page_urls"].append(value_of(element, "AXURL") or None)
                parent = attr(element, "AXParent")
                cf.CFRelease(element)
                element = parent
                if not element:
                    break
                role = value_of(element, "AXRole")
            if out["page_urls"]:
                out["page_url"] = out["page_urls"][-1]
            if element:
                cf.CFRelease(element)
        except Exception:
            pass
        return out

    def _claude_pid(self) -> int | None:
        proc = run(["pgrep", "-a", "-x", APP_NAME])  # -a: our own ancestors count too
        pids = [int(x) for x in proc.stdout.split() if x.isdigit()]
        return min(pids) if pids else None

    def window_nodes(self, max_nodes: int = 12000, max_depth: int = 80) -> list[dict] | None:
        """The app window's accessibility tree as a flat list, or None when macOS will not give it.

        Each node: {"i", "parent", "depth", "role", "subrole", "title", "description", "value"}.
        Read-only: nothing is pressed or typed.
        """
        if self.ui_permission_status().get("granted") is not True:
            return None
        pid = self._claude_pid()
        if pid is None:
            return None
        try:
            h = self._ax()
            ax, cf, value_of, children = h["ax"], h["cf"], h["value_of"], h["children"]
            root = ax.AXUIElementCreateApplication(pid)
            if not root:
                return None
            nodes, arrays = [], []
            stack = [(root, -1, 0)]
            while stack and len(nodes) < max_nodes:
                element, parent, depth = stack.pop()
                role = value_of(element, "AXRole", 400) or ""
                value = value_of(element, "AXValue", 200000 if role in ("AXTextArea", "AXTextField") else 4000)
                node = {"i": len(nodes), "parent": parent, "depth": depth,
                        "role": role,
                        "subrole": value_of(element, "AXSubrole", 400) or "",
                        "title": value_of(element, "AXTitle", 2000) or "",
                        "description": value_of(element, "AXDescription", 2000) or "",
                        "value": value if isinstance(value, (str, bool)) else (value if value is None else int(value))}
                nodes.append(node)
                if depth < max_depth:
                    arr, kids = children(element)
                    if arr:
                        arrays.append(arr)
                    for kid in reversed(kids):  # reversed: the stack then yields them in screen order
                        stack.append((kid, node["i"], depth + 1))
            for arr in arrays:
                cf.CFRelease(arr)
            cf.CFRelease(root)
            return nodes
        except Exception:
            return None

    # ----------------------------------------------------------- screenshot
    def screen_capture_status(self) -> dict:
        try:
            import Quartz  # type: ignore
            granted = bool(Quartz.CGPreflightScreenCaptureAccess())
        except Exception as exc:
            return {"granted": None, "detail": f"could not ask macOS ({type(exc).__name__})"}
        return {"granted": granted, "detail": "Screen Recording permission granted" if granted else
                "Screen Recording permission is NOT granted to the program running this command"}

    def app_windows(self) -> list[dict]:
        """On-screen windows of Claude Desktop, largest first: {"id", "title", "bounds"}."""
        try:
            import Quartz  # type: ignore
        except Exception:
            return []
        rows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0) or []
        out = []
        for w in rows:
            if w.get("kCGWindowOwnerName") != APP_NAME or w.get("kCGWindowLayer") != 0:
                continue
            b = dict(w.get("kCGWindowBounds") or {})
            out.append({"id": int(w.get("kCGWindowNumber")), "title": w.get("kCGWindowName") or "",
                        "bounds": {"x": int(b.get("X", 0)), "y": int(b.get("Y", 0)),
                                   "width": int(b.get("Width", 0)), "height": int(b.get("Height", 0))}})
        return sorted(out, key=lambda w: w["bounds"]["width"] * w["bounds"]["height"], reverse=True)

    def screenshot_window(self, path: Path) -> dict:
        """Save a picture of the Claude Desktop window (not the whole screen) with the OS's own tool."""
        self.require_app()
        perm = self.screen_capture_status()
        if perm.get("granted") is False:
            raise CliError("screen_permission_missing",
                           f"Cannot take a screenshot: {perm['detail']}. Nothing was captured.",
                           hint="System Settings > Privacy & Security > Screen Recording: allow the program that runs "
                                "this command ('app doctor' names it), then start that program again.", os_name=self.name)
        windows = self.app_windows()
        if not windows:
            raise CliError("window_not_found", "Claude Desktop has no window on screen (closed, minimized or on another Space).",
                           hint="Run 'app focus' and try again.", os_name=self.name)
        win = windows[0]
        proc = run(["screencapture", "-x", "-o", "-l", str(win["id"]), str(path)])
        if proc.returncode != 0 or not path.is_file() or path.stat().st_size == 0:
            raise CliError("screenshot_failed", f"screencapture did not write {path}: {(proc.stderr or proc.stdout).strip() or 'no output'}",
                           hint=self.ui_permission_note, os_name=self.name)
        return {"scope": "window", "window_id": win["id"], "window_title": win["title"], "bounds": win["bounds"],
                "tool": "screencapture", "screen_recording_granted": perm.get("granted")}

    # ----------------------------------------------------------- permission
    SETTINGS_PANES = {"accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
                      "screen-recording": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"}

    def permission_holder(self) -> dict:
        """Which program macOS asks the grant for: the chain of processes that started this command."""
        import os
        import sys
        chain, pid = [], os.getpid()
        for _ in range(12):
            proc = run(["ps", "-o", "ppid=,comm=", "-p", str(pid)])
            parts = proc.stdout.strip().split(None, 1)
            if proc.returncode != 0 or len(parts) < 2:
                break
            chain.append({"pid": pid, "program": parts[1]})
            pid = int(parts[0])
            if pid <= 1:
                break
        apps = [c["program"] for c in chain if ".app/" in c["program"]]
        return {"python": sys.executable, "process_chain": chain,
                "likely_holder": apps[-1] if apps else (chain[-1]["program"] if chain else sys.executable),
                "note": "macOS lists the grant under the program that started this command, which is often a helper "
                        "(a terminal's pty helper, an editor's helper), not 'Terminal'. If several are listed in "
                        "process_chain, allow the outermost .app or the helper macOS names in its prompt."}

    def request_ui_permission(self) -> dict:
        """Ask macOS to show its own Accessibility prompt for this program. Grants nothing by itself."""
        try:
            import ctypes
            ax = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
            cf = ctypes.cdll.LoadLibrary(
                "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
            vp = ctypes.c_void_p
            cf.CFDictionaryCreate.restype = vp
            cf.CFDictionaryCreate.argtypes = [vp, ctypes.POINTER(vp), ctypes.POINTER(vp), ctypes.c_long, vp, vp]
            cf.CFRelease.argtypes = [vp]
            ax.AXIsProcessTrustedWithOptions.restype = ctypes.c_bool
            ax.AXIsProcessTrustedWithOptions.argtypes = [vp]
            key = vp.in_dll(ax, "kAXTrustedCheckOptionPrompt")
            true = vp.in_dll(cf, "kCFBooleanTrue")
            options = cf.CFDictionaryCreate(
                None, (vp * 1)(key), (vp * 1)(true), 1,
                ctypes.addressof(vp.in_dll(cf, "kCFTypeDictionaryKeyCallBacks")),
                ctypes.addressof(vp.in_dll(cf, "kCFTypeDictionaryValueCallBacks")))
            granted = bool(ax.AXIsProcessTrustedWithOptions(options))
            cf.CFRelease(options)
        except Exception as exc:
            return {"requested": False, "granted": None, "detail": f"could not ask macOS ({type(exc).__name__}: {exc})"}
        return {"requested": not granted, "granted": granted,
                "detail": "already granted" if granted else
                "macOS was asked to show its Accessibility prompt; a person has to allow it in System Settings"}

    def open_permission_settings(self, which: str = "accessibility") -> str:
        url = self.SETTINGS_PANES[which]
        self.open_url(url)
        return url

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
