# -*- mode: python ; coding: utf-8 -*-
"""在 Windows 上生成可独立运行的单文件版本。"""
from pathlib import Path
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

root = Path(SPECPATH)
product = "彩色图像处理系统"
version = (1, 3, 0, 0)


def version_info(name):
    text = ".".join(map(str, version))
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=version, prodvers=version, mask=0x3f, flags=0, OS=0x40004,
                          fileType=1, subtype=0, date=(0, 0)),
        kids=[
            StringFileInfo([StringTable("080404B0", [
                StringStruct("ProductName", product),
                StringStruct("ProductVersion", text),
                StringStruct("FileDescription", name),
                StringStruct("FileVersion", text),
                StringStruct("InternalName", "ColorImageStudio"),
                StringStruct("OriginalFilename", name + ".exe"),
                StringStruct("LegalCopyright", "GPL-3.0-only"),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0804, 1200])]),
        ],
    )


a = Analysis(
    [str(root / "main.py")], pathex=[str(root)],
    excludes=[
        "tkinter", "idlelib", "pdb", "doctest", "pydoc", "test", "numpy.testing",
        "PyQt5.QtQuick", "PyQt5.QtQml", "PyQt5.QtNetwork", "PyQt5.QtWebSockets",
        "PIL.ImageTk", "PIL._imagingtk", "PIL.AvifImagePlugin", "PIL._avif",
        "PIL.PdfImagePlugin", "PIL.PdfParser", "PIL.EpsImagePlugin",
    ],
)


def keep_binary(entry):
    path = Path(entry[0])
    if "PyQt5" not in path.parts:
        return True
    if "plugins" in path.parts:
        return path.name.lower() in {
            "qwindows.dll", "qwindowsvistastyle.dll", "qjpeg.dll", "qico.dll",
            "qgif.dll", "qtiff.dll", "qwebp.dll",
        }
    if path.name.lower().startswith("qt5") and path.suffix.lower() == ".dll":
        return path.stem.lower() in {"qt5core", "qt5gui", "qt5widgets"}
    return path.name.lower() not in {"opengl32sw.dll", "d3dcompiler_47.dll", "libegl.dll", "libglesv2.dll"}


# 使用 QWidget 的光栅绘制路径。只保留 Windows 平台和实际使用的图像插件。
a.binaries = [entry for entry in a.binaries if keep_binary(entry)]
a.datas = [entry for entry in a.datas if "translations" not in Path(entry[0]).parts]
pyz = PYZ(a.pure)


name = product + "-优化版"
portable = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name=name, console=False, upx=False,
    icon=str(root / "studio.ico"), version=version_info(name),
)
