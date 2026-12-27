# -*- mode: python ; coding: utf-8 -*-
# Build with: pyinstaller ScreenToChatGPT.spec
import os
import re

import comtypes.client
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

# Creates the UI Automation bindings now, so the exe doesn't have to.
comtypes.client.GetModule("UIAutomationCore.dll")

version = re.search(r'"(.+)"', open(os.path.join(SPECPATH, "screentochatgpt", "__init__.py")).read().split("__version__")[1]).group(1)
numbers = tuple(int(n) for n in version.split(".")) + (0,)

a = Analysis(
    ["capture_gui.py"],
    datas=[("app.ico", "."), ("screentochatgpt/ui", "screentochatgpt/ui")],
    hiddenimports=["comtypes.gen.UIAutomationClient", "comtypes.stream", "win32com.shell.shell"],
    excludes=["tkinter", "numpy", "PyQt5", "PyQt6", "PySide6", "gi", "cefpython3", "pytest",
              "openai", "matplotlib", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="ScreenToChatGPT",
    icon=["app.ico"],
    console=False,
    upx=False,          # packed files set off antivirus warnings
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "Chethiya Rathnasekara"),
            StringStruct("FileDescription", "ScreenToChatGPT"),
            StringStruct("FileVersion", version),
            StringStruct("ProductName", "ScreenToChatGPT"),
            StringStruct("ProductVersion", version)])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])])]),
)
