"""桌面宠物入口。重复启动时只会让已有的宠物显示出来。"""

import ctypes
import os
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Qt 6.5+ 的 xcb 插件需要 libxcb-cursor。系统没装时用项目自带的那份。
try:
    ctypes.CDLL("libxcb-cursor.so.0", mode=ctypes.RTLD_GLOBAL)
except OSError:
    ctypes.CDLL(str(ROOT / "vendor" / "libxcb-cursor.so.0"), mode=ctypes.RTLD_GLOBAL)

# Wayland 不允许程序自己决定窗口位置，走 XWayland 才能移动和置顶。
if os.environ.get("XDG_SESSION_TYPE") == "wayland" and os.environ.get("DISPLAY"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from pet.config import USER_SKINS_DIR, Settings
from pet.controller import PetController
from pet.ui.animation import SKIN_ERRORS, SpriteSet, discover_skins
from pet.ui.tray import Tray

SERVER_NAME = f"desktop-pet-{os.getuid()}"


def already_running() -> bool:
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    return socket.waitForConnected(500)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("desktop-pet")
    app.setQuitOnLastWindowClosed(False)

    if already_running():
        print("桌面宠物已经在运行")
        return 0
    QLocalServer.removeServer(SERVER_NAME)  # 清理异常退出留下的套接字
    server = QLocalServer()
    if not server.listen(SERVER_NAME):
        print(f"无法创建单实例套接字：{server.errorString()}", file=sys.stderr)

    skins = discover_skins(ROOT / "assets", USER_SKINS_DIR)
    skin_map = {sid: path for sid, _, path in skins}
    settings = Settings.load()
    if settings.skin not in skin_map:
        settings.skin = "golden_cat" if "golden_cat" in skin_map else skins[0][0]

    try:
        sprites = SpriteSet(skin_map[settings.skin])
    except SKIN_ERRORS as e:
        print(f"外观 {settings.skin} 加载失败，改用默认外观：{e}", file=sys.stderr)
        settings.skin = "golden_cat"
        sprites = SpriteSet(skin_map[settings.skin])
    if settings.click_through and not QSystemTrayIcon.isSystemTrayAvailable():
        settings.click_through = False  # 没有托盘就没法再关掉穿透

    controller = PetController(sprites, settings, skins)
    tray = Tray(controller)  # noqa: F841 需要保持引用

    def on_second_launch():
        server.nextPendingConnection().deleteLater()
        controller.set_user_hidden(False)
        if controller.settings.click_through:
            controller.set_click_through(False)  # 重新启动一次即可找回被穿透的宠物

    server.newConnection.connect(on_second_launch)
    app.aboutToQuit.connect(controller.shutdown)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: app.quit())

    controller.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
