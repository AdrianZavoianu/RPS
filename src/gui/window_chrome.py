"""Custom window chrome: no native caption, window controls at the end of the header row.

On Windows the native caption is removed while the native frame styles stay on, so
the window keeps edge resizing, Aero Snap, the minimize/maximize animations, the
system menu (Alt+Space) and the DWM shadow. The window's own header row becomes the
caption: dragging it moves the window and double-clicking it maximizes/restores,
except over interactive children such as buttons.

Dialogs, message boxes included, get the same treatment from one application-wide
hook (``install_dialog_chrome_filter``): a title row with the dialog title and its
close (and, for large resizable dialogs, maximize/restore) button replaces the native
caption without each dialog building it.

Other platforms (WSL/X11, the offscreen test platform) keep the native frame and
hide the custom controls, so a window is never left without a way to move or close.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PyQt6 import sip
from PyQt6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QEvent, QObject, QPoint
from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QCursor, QGuiApplication, QIcon
from PyQt6.QtWidgets import (
    QAbstractButton,
    QAbstractSlider,
    QAbstractSpinBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from gui.design_tokens import PALETTE
from gui.icons.qt_adapter import IconColors, get_icon

# Win32 hit-test results (WM_NCHITTEST)
HTCLIENT = 1
HTCAPTION = 2
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

# Children of the header that keep their own mouse handling instead of dragging the window.
_INTERACTIVE_TYPES = (QAbstractButton, QComboBox, QLineEdit, QAbstractSpinBox, QAbstractSlider)

CAPTION_BUTTON_SIZE = QSize(40, 28)
CAPTION_ICON_SIZE = 16


def native_chrome_supported() -> bool:
    """True when the window is drawn by the native Windows platform plugin."""
    return sys.platform == "win32" and QGuiApplication.platformName() == "windows"


def install_window_chrome(
    window: QWidget, title_bar: QWidget, *, minimize: bool = True
) -> "WindowControls":
    """Remove the native caption of ``window`` and make ``title_bar`` its drag area.

    Call before the window is first shown. Returns the controls widget, which the
    caller places at the end of the header row. Where custom chrome is unsupported
    the native frame is kept and the returned controls are hidden. Pass
    ``minimize=False`` for an owned modal window: minimized, it would have no taskbar
    button to come back from while it still blocks its owner.
    """
    if not native_chrome_supported():
        controls = WindowControls(window, minimize=minimize)
        controls.hide()
        return controls
    if window.isVisible():
        raise RuntimeError("install_window_chrome must run before the window is shown")
    # A dialog with its own header row must not also get the dialog title row.
    window.setProperty("rpsDialogChrome", True)
    window.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    native = _NativeChrome(window, title_bar, minimize=minimize)
    return WindowControls(window, native, minimize=minimize)


# ---------------------------------------------------------------------------
# Dialogs
# ---------------------------------------------------------------------------

DIALOG_TITLE_HEIGHT = 44
_RESIZED = Qt.WidgetAttribute.WA_Resized
# Resizable dialogs at least this large also offer maximize/restore; a short form
# gains nothing but empty space from it.
DIALOG_MAXIMIZE_MIN_WIDTH = 640
DIALOG_MAXIMIZE_MIN_HEIGHT = 480
# Gap kept between the title row and the dialog's own content.
DIALOG_CONTENT_GAP = 4


def dialog_is_resizable(dialog: QDialog) -> bool:
    layout = dialog.layout()
    if layout is not None and layout.sizeConstraint() == layout.SizeConstraint.SetFixedSize:
        return False
    return dialog.minimumSize() != dialog.maximumSize()


class DialogTitleBar(QWidget):
    """Title row overlaid on the top of a dialog: its title, then its window controls.

    The bar is not part of the dialog's layout; the layout's top margin is moved
    below it, so any dialog (QMessageBox included) gets it without being rebuilt.
    """

    def __init__(
        self,
        dialog: QDialog,
        native: _NativeChrome | None,
        *,
        maximize: bool,
        left_margin: int = 20,
        decide_on_show: bool = False,
    ):
        super().__init__(dialog)
        self._dialog = dialog
        self._native = native
        self._decide_on_show = decide_on_show
        self.setObjectName("dialogTitleBar")
        self.setStyleSheet("QWidget#dialogTitleBar { background: transparent; }")
        layout = QHBoxLayout(self)
        # The title starts where the dialog's content starts.
        layout.setContentsMargins(left_margin, 0, 8, 0)
        layout.setSpacing(8)
        self.title_label = QLabel(dialog.windowTitle())
        self.title_label.setObjectName("dialogTitle")
        self.title_label.setStyleSheet(
            f"color: {PALETTE['text_primary']}; font-size: 14px; font-weight: 600;"
        )
        layout.addWidget(self.title_label, 1)
        self.controls = WindowControls(dialog, native, minimize=False, maximize=maximize)
        layout.addWidget(self.controls)
        # Owned by the bar, so a pending refit dies with it.
        self._refit = QTimer(self)
        self._refit.setSingleShot(True)
        self._refit.setInterval(0)
        self._refit.timeout.connect(self._fit)
        dialog.installEventFilter(self)
        self._fit()

    def eventFilter(self, watched, event):
        if sip.isdeleted(self):
            return False
        if watched is self._dialog:
            if event.type() == QEvent.Type.Resize:
                self._fit()
            elif event.type() == QEvent.Type.Show:
                if self._decide_on_show:
                    self._decide_on_show = False
                    self._set_maximize(dialog_offers_maximize(self._dialog))
                # Filters see Show before the dialog's own showEvent, where QMessageBox
                # settles its final size: fit again once that has run.
                self._fit()
                self._refit.start()
            elif event.type() == QEvent.Type.WindowTitleChange:
                self.title_label.setText(self._dialog.windowTitle())
        return False

    def _set_maximize(self, maximize: bool) -> None:
        self.controls.maximize_button.setVisible(maximize)
        if self._native is not None:
            self._native.set_maximize(maximize)

    def _fit(self) -> None:
        self.setGeometry(0, 0, self._dialog.width(), DIALOG_TITLE_HEIGHT)
        self.raise_()


def install_dialog_chrome(dialog: QDialog) -> DialogTitleBar | None:
    """Replace the native caption of ``dialog`` with a ``DialogTitleBar``.

    Call before the dialog is visible. Qt creates a dialog's native window before it
    polishes it, so changing the flags here makes Qt recreate that (still hidden)
    window. Returns None where custom chrome is unsupported (the native caption stays).
    """
    if not native_chrome_supported():
        return None
    if dialog.isVisible():
        raise RuntimeError("install_dialog_chrome must run before the dialog is shown")
    # Mark first: changing the window flags polishes the dialog again.
    dialog.setProperty("rpsDialogChrome", True)
    # A dialog that measures its content while it is built is polished before it is
    # sized; its maximize button is then decided when it is first shown.
    sized = dialog.testAttribute(_RESIZED)
    maximize = dialog_offers_maximize(dialog) if sized else False
    dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    native = _NativeChrome(dialog, None, minimize=False, maximize=maximize)
    left_margin = 20
    layout = dialog.layout()
    if layout is not None:
        margins = layout.contentsMargins()
        left_margin = max(margins.left(), 12)
        new_top = DIALOG_TITLE_HEIGHT + min(margins.top(), DIALOG_CONTENT_GAP)
        grow = new_top - margins.top()
        margins.setTop(new_top)
        layout.setContentsMargins(margins)
        # The title row takes the place of the native caption: keep the content area
        # the dialog asked for instead of squeezing it.
        if dialog.minimumHeight() > 0:
            dialog.setMinimumHeight(dialog.minimumHeight() + grow)
        if dialog.testAttribute(_RESIZED):
            dialog.resize(dialog.width(), dialog.height() + grow)
    bar = DialogTitleBar(
        dialog, native, maximize=maximize, left_margin=left_margin, decide_on_show=not sized
    )
    native.title_bar = bar
    return bar


def dialog_offers_maximize(dialog: QDialog) -> bool:
    """Maximize/restore only for resizable dialogs large enough to use the room."""
    width = max(dialog.minimumWidth(), dialog.width())
    height = max(dialog.minimumHeight(), dialog.height())
    return (
        dialog_is_resizable(dialog)
        and width >= DIALOG_MAXIMIZE_MIN_WIDTH
        and height >= DIALOG_MAXIMIZE_MIN_HEIGHT
    )


class _DialogChromeInstaller(QObject):
    """Installs dialog chrome on every dialog just before it is first shown."""

    def eventFilter(self, watched, event):
        if (
            event.type() == QEvent.Type.Polish
            and isinstance(watched, QDialog)
            and not isinstance(watched, QFileDialog)
            and watched.isWindow()
            and not watched.property("rpsDialogChrome")
            and not watched.isVisible()
        ):
            install_dialog_chrome(watched)
        return False


_DIALOG_INSTALLER: _DialogChromeInstaller | None = None


def install_dialog_chrome_filter(app: QCoreApplication) -> None:
    """Give every QDialog the custom title row (no-op where unsupported)."""
    global _DIALOG_INSTALLER
    if not native_chrome_supported() or _DIALOG_INSTALLER is not None:
        return
    _DIALOG_INSTALLER = _DialogChromeInstaller(app)
    app.installEventFilter(_DIALOG_INSTALLER)


# ---------------------------------------------------------------------------
# Window controls (minimize / maximize-restore / close)
# ---------------------------------------------------------------------------


def _mono(color: str) -> IconColors:
    return IconColors(color, color, color, PALETTE["text_muted"], color)


class _CaptionButton(QPushButton):
    """Icon-only caption button whose glyph brightens on hover."""

    def __init__(self, *, close: bool):
        super().__init__()
        self._close = close
        self._normal_icon = QIcon()
        self._hover_icon = QIcon()
        self.setObjectName("captionCloseButton" if close else "captionButton")
        # Native caption buttons are not tab stops; Alt+Space reaches the same commands.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(CAPTION_BUTTON_SIZE)
        self.setIconSize(QSize(CAPTION_ICON_SIZE, CAPTION_ICON_SIZE))

    def set_glyph(self, semantic_id: str, label: str) -> None:
        hover_color = "#ffffff" if self._close else PALETTE["text_primary"]
        self._normal_icon = get_icon(semantic_id, colors=_mono(PALETTE["text_secondary"]))
        self._hover_icon = get_icon(semantic_id, colors=_mono(hover_color))
        self.setIcon(self._hover_icon if self.underMouse() else self._normal_icon)
        self.setToolTip(label)
        self.setAccessibleName(label)

    def enterEvent(self, event):
        self.setIcon(self._hover_icon)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setIcon(self._normal_icon)
        super().leaveEvent(event)


class WindowControls(QWidget):
    """Minimize, maximize/restore and close buttons for a captionless window.

    ``chrome_active`` is True once ``install_window_chrome`` removed the native
    caption; inactive controls stay hidden and need no place in the header.

    With native chrome the buttons send the same WM_SYSCOMMANDs as native caption
    buttons. Qt's own showNormal() cannot restore a frameless window that was
    maximized at its first show (verified on Qt 6.11), which both RPS windows are.
    """

    def __init__(
        self,
        window: QWidget,
        native: _NativeChrome | None = None,
        *,
        minimize: bool = True,
        maximize: bool = True,
    ):
        super().__init__()
        self._window = window
        self._native = native
        self.chrome_active = native is not None
        self.setObjectName("windowControls")
        self.setStyleSheet(f"""
            QPushButton#captionButton, QPushButton#captionCloseButton {{
                background-color: transparent;
                border: none;
                border-radius: 4px;
                padding: 0px;
                /* Pin the caption size: app rules for dialog buttons (QMessageBox
                   min-width) would otherwise override setFixedSize */
                min-width: {CAPTION_BUTTON_SIZE.width()}px;
                max-width: {CAPTION_BUTTON_SIZE.width()}px;
                min-height: {CAPTION_BUTTON_SIZE.height()}px;
                max-height: {CAPTION_BUTTON_SIZE.height()}px;
            }}
            QPushButton#captionButton:hover {{
                background-color: {PALETTE['bg_caption_hover']};
            }}
            QPushButton#captionButton:pressed {{
                background-color: {PALETTE['bg_caption_pressed']};
            }}
            QPushButton#captionCloseButton:hover {{
                background-color: {PALETTE['error_hover']};
            }}
            QPushButton#captionCloseButton:pressed {{
                background-color: {PALETTE['error']};
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.minimize_button = _CaptionButton(close=False)
        self.minimize_button.set_glyph("window.minimize", "Minimize")
        self.minimize_button.clicked.connect(self._minimize)

        self.maximize_button = _CaptionButton(close=False)
        self.maximize_button.clicked.connect(self._toggle_maximized)

        self.close_button = _CaptionButton(close=True)
        self.close_button.set_glyph("core.close", "Close")
        self.close_button.clicked.connect(window.close)

        self.minimize_button.setVisible(minimize)
        self.maximize_button.setVisible(maximize)
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            layout.addWidget(button)

        self._sync_maximize_button()
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        # The window keeps delivering events while it tears down its children.
        if sip.isdeleted(self):
            return False
        if watched is self._window and event.type() == QEvent.Type.WindowStateChange:
            self._sync_maximize_button()
        return False

    def _minimize(self) -> None:
        if self._native is not None:
            self._native.system_command(SC_MINIMIZE)
        else:
            self._window.showMinimized()

    def _toggle_maximized(self) -> None:
        maximized = self._window.isMaximized()
        if self._native is not None:
            self._native.system_command(SC_RESTORE if maximized else SC_MAXIMIZE)
        elif maximized:
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def _sync_maximize_button(self) -> None:
        if self._window.isMaximized():
            self.maximize_button.set_glyph("window.restore", "Restore Down")
        else:
            self.maximize_button.set_glyph("window.maximize", "Maximize")


# ---------------------------------------------------------------------------
# Hit testing (pure, platform independent)
# ---------------------------------------------------------------------------


def classify_edge(x: int, y: int, width: int, height: int, border: int) -> int:
    """Return the resize hit code for a window-local point, or HTCLIENT."""
    if border <= 0:
        return HTCLIENT
    left = x < border
    right = x >= width - border
    top = y < border
    bottom = y >= height - border
    if top:
        return HTTOPLEFT if left else HTTOPRIGHT if right else HTTOP
    if bottom:
        return HTBOTTOMLEFT if left else HTBOTTOMRIGHT if right else HTBOTTOM
    if left:
        return HTLEFT
    if right:
        return HTRIGHT
    return HTCLIENT


def is_drag_point(title_bar: QWidget, global_pos: QPoint) -> bool:
    """True when ``global_pos`` is on the header but not on an interactive child."""
    if not title_bar.isVisible():
        return False
    local = title_bar.mapFromGlobal(global_pos)
    if not title_bar.rect().contains(local):
        return False
    widget = title_bar.childAt(local)
    while widget is not None and widget is not title_bar:
        if isinstance(widget, _INTERACTIVE_TYPES):
            return False
        widget = widget.parentWidget()
    return True


# ---------------------------------------------------------------------------
# Win32 integration
# ---------------------------------------------------------------------------

WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
WM_NCDESTROY = 0x0082
WM_SYSCOMMAND = 0x0112
SC_MINIMIZE = 0xF020
SC_MAXIMIZE = 0xF030
SC_RESTORE = 0xF120

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
SWP_FRAME_ONLY = (
    0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
)  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
SM_CXSIZEFRAME = 32
SM_CXPADDEDBORDER = 92
MONITOR_DEFAULTTONEAREST = 2


class _MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


class _NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class _Win32:
    """Typed bindings for the few user32/dwmapi calls the chrome needs."""

    def __init__(self):
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        dwmapi = ctypes.WinDLL("dwmapi")
        HWND = wintypes.HWND

        def bind(dll, name, restype, *argtypes):
            fn = getattr(dll, name)
            fn.restype = restype
            fn.argtypes = argtypes
            return fn

        self.GetWindowLongPtrW = bind(
            user32, "GetWindowLongPtrW", ctypes.c_ssize_t, HWND, ctypes.c_int
        )
        self.SetWindowLongPtrW = bind(
            user32, "SetWindowLongPtrW", ctypes.c_ssize_t, HWND, ctypes.c_int, ctypes.c_ssize_t
        )
        self.SetWindowPos = bind(
            user32, "SetWindowPos", wintypes.BOOL, HWND, HWND,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT,
        )  # fmt: skip
        self.GetWindowRect = bind(
            user32, "GetWindowRect", wintypes.BOOL, HWND, ctypes.POINTER(wintypes.RECT)
        )
        self.IsZoomed = bind(user32, "IsZoomed", wintypes.BOOL, HWND)
        self.MonitorFromWindow = bind(
            user32, "MonitorFromWindow", wintypes.HMONITOR, HWND, wintypes.DWORD
        )
        self.GetMonitorInfoW = bind(
            user32, "GetMonitorInfoW", wintypes.BOOL, wintypes.HMONITOR,
            ctypes.POINTER(_MONITORINFO),
        )  # fmt: skip
        self.GetDpiForWindow = bind(user32, "GetDpiForWindow", wintypes.UINT, HWND)
        self.GetSystemMetricsForDpi = bind(
            user32, "GetSystemMetricsForDpi", ctypes.c_int, ctypes.c_int, wintypes.UINT
        )
        self.PostMessageW = bind(
            user32, "PostMessageW", wintypes.BOOL, HWND, wintypes.UINT, wintypes.WPARAM,
            wintypes.LPARAM,
        )  # fmt: skip
        self.DwmExtendFrameIntoClientArea = bind(
            dwmapi, "DwmExtendFrameIntoClientArea", ctypes.c_long, HWND, ctypes.POINTER(_MARGINS)
        )

    def check(self, ok, what: str) -> None:
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error(), f"{what} failed")

    def restore_frame_styles(
        self, hwnd: int, *, minimize: bool, maximize: bool, resizable: bool
    ) -> None:
        """Give the captionless popup window back the styles that drive native behaviour.

        The caption style keeps the system menu, the shadow and the window animations;
        the box styles decide what the taskbar, Win+Arrow and Aero Snap may do.
        """
        ctypes.set_last_error(0)
        style = self.GetWindowLongPtrW(hwnd, GWL_STYLE)
        if style == 0 and ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error(), "GetWindowLongPtrW failed")
        managed = WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
        wanted = WS_CAPTION | WS_SYSMENU
        if resizable:
            wanted |= WS_THICKFRAME
        if minimize:
            wanted |= WS_MINIMIZEBOX
        if maximize:
            wanted |= WS_MAXIMIZEBOX
        ctypes.set_last_error(0)
        previous = self.SetWindowLongPtrW(hwnd, GWL_STYLE, (style & ~managed) | wanted)
        if previous == 0 and ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error(), "SetWindowLongPtrW failed")
        # A one-pixel sheet of DWM frame brings back the shadow and rounded corners.
        margins = _MARGINS(1, 1, 1, 1)
        hr = self.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
        if hr != 0:
            raise OSError(f"DwmExtendFrameIntoClientArea failed: HRESULT 0x{hr & 0xFFFFFFFF:08X}")
        self.check(self.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_FRAME_ONLY), "SetWindowPos")

    def window_rect(self, hwnd: int) -> wintypes.RECT:
        rect = wintypes.RECT()
        self.check(self.GetWindowRect(hwnd, ctypes.byref(rect)), "GetWindowRect")
        return rect

    def work_area(self, hwnd: int) -> wintypes.RECT:
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        monitor = self.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        self.check(self.GetMonitorInfoW(monitor, ctypes.byref(info)), "GetMonitorInfoW")
        return info.rcWork

    def resize_border(self, hwnd: int) -> int:
        """Native resize-frame thickness in physical pixels for the window's DPI."""
        dpi = self.GetDpiForWindow(hwnd)
        return self.GetSystemMetricsForDpi(SM_CXSIZEFRAME, dpi) + self.GetSystemMetricsForDpi(
            SM_CXPADDEDBORDER, dpi
        )


class _NativeChrome(QObject):
    """Per-window link between a Qt window and its native handle (parented to the window)."""

    def __init__(
        self,
        window: QWidget,
        title_bar: QWidget | None,
        *,
        minimize: bool = True,
        maximize: bool = True,
    ):
        super().__init__(window)
        self.window = window
        self.title_bar = title_bar
        self._minimize = minimize
        self._maximize = maximize
        self._hwnd: int | None = None
        window.installEventFilter(self)
        if window.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            self._attach()

    def eventFilter(self, watched, event):
        if sip.isdeleted(self):
            return False
        if watched is self.window and event.type() in (QEvent.Type.Show, QEvent.Type.WinIdChange):
            self._attach()
        return False

    def _attach(self) -> None:
        hwnd = int(self.window.winId())
        if hwnd == self._hwnd:
            return
        _native_filter().track(hwnd, self)
        _win32().restore_frame_styles(
            hwnd, minimize=self._minimize, maximize=self._maximize, resizable=self.is_resizable()
        )
        self._hwnd = hwnd

    def set_maximize(self, maximize: bool) -> None:
        """Change whether the window may maximize, re-applying the frame styles if attached."""
        self._maximize = maximize
        if self._hwnd is not None:
            _win32().restore_frame_styles(
                self._hwnd,
                minimize=self._minimize,
                maximize=maximize,
                resizable=self.is_resizable(),
            )

    def system_command(self, command: int) -> None:
        """Post a WM_SYSCOMMAND, as a native caption button would."""
        win32 = _win32()
        hwnd = int(self.window.winId())
        win32.check(win32.PostMessageW(hwnd, WM_SYSCOMMAND, command, 0), "PostMessageW")

    def is_resizable(self) -> bool:
        return self.window.minimumSize() != self.window.maximumSize()


class _ChromeEventFilter(QAbstractNativeEventFilter):
    """Application-wide filter answering caption/frame messages for tracked windows."""

    def __init__(self):
        super().__init__()
        self._targets: dict[int, _NativeChrome] = {}

    def track(self, hwnd: int, target: _NativeChrome) -> None:
        self._targets = {h: t for h, t in self._targets.items() if t is not target}
        self._targets[hwnd] = target

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) != b"windows_generic_MSG" or not self._targets:
            return False, 0
        msg = wintypes.MSG.from_address(int(message))
        hwnd = msg.hWnd
        target = self._targets.get(hwnd) if hwnd else None
        if target is None:
            return False, 0
        if msg.message == WM_NCDESTROY or sip.isdeleted(target):
            self._targets.pop(hwnd, None)
            return False, 0
        if msg.message == WM_NCCALCSIZE:
            # Claim the whole window as client area: no caption, no visible frame.
            if msg.wParam:
                win32 = _win32()
                if win32.IsZoomed(hwnd):
                    # A maximized window overhangs the monitor by its frame; keep the
                    # client inside the work area so nothing is clipped or covers the taskbar.
                    # TODO: an auto-hide taskbar cannot be revealed while maximized
                    # (no 1px gap is left); add it if a user runs with auto-hide.
                    work = win32.work_area(hwnd)
                    rect = _NCCALCSIZE_PARAMS.from_address(msg.lParam).rgrc[0]
                    rect.left = max(rect.left, work.left)
                    rect.top = max(rect.top, work.top)
                    rect.right = min(rect.right, work.right)
                    rect.bottom = min(rect.bottom, work.bottom)
            return True, 0
        if msg.message == WM_NCHITTEST:
            return True, self._hit_test(hwnd, msg.lParam, target)
        return False, 0

    @staticmethod
    def _hit_test(hwnd: int, lparam: int, target: _NativeChrome) -> int:
        win32 = _win32()
        x = ctypes.c_short(lparam & 0xFFFF).value
        y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
        rect = win32.window_rect(hwnd)
        resizable = target.is_resizable() and not win32.IsZoomed(hwnd)
        border = win32.resize_border(hwnd) if resizable else 0
        edge = classify_edge(
            x - rect.left, y - rect.top, rect.right - rect.left, rect.bottom - rect.top, border
        )
        if edge != HTCLIENT:
            return edge
        title_bar = target.title_bar
        if title_bar is not None and is_drag_point(title_bar, QCursor.pos()):
            return HTCAPTION
        return HTCLIENT


_WIN32: _Win32 | None = None
_FILTER: _ChromeEventFilter | None = None


def _win32() -> _Win32:
    global _WIN32
    if _WIN32 is None:
        _WIN32 = _Win32()
    return _WIN32


def _native_filter() -> _ChromeEventFilter:
    global _FILTER
    if _FILTER is None:
        app = QCoreApplication.instance()
        if app is None:
            raise RuntimeError("Window chrome needs a QApplication")
        _FILTER = _ChromeEventFilter()
        app.installNativeEventFilter(_FILTER)
    return _FILTER
