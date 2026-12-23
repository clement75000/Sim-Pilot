"""The few things only Windows does, through its own API with ctypes: no PowerShell, which Smart App Control
restricts, and no program of ours that it would block.

Shortcuts are made by the shell's own IShellLink, the folder picker is the shell's IFileOpenDialog, and the entry in
Settings, Apps is a key in the user's registry. Nothing here needs administrator rights.
"""
import ctypes
import os
import threading

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SimPilot"
WINDOWS = os.name == "nt"

if WINDOWS:
    from ctypes import POINTER, WINFUNCTYPE, byref, c_ulong, c_void_p, c_wchar_p, wintypes
    import winreg

    ole32 = ctypes.OleDLL("ole32")
    shell32 = ctypes.WinDLL("shell32")
    user32 = ctypes.WinDLL("user32")
    ole32.CoTaskMemFree.restype = None
    ole32.CoTaskMemFree.argtypes = [c_void_p]
    user32.GetForegroundWindow.restype = wintypes.HWND

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]

    def guid(text):
        g = GUID()
        ole32.CLSIDFromString(c_wchar_p("{" + text + "}"), byref(g))
        return g

    def method(obj, index, *argtypes):
        """A COM method of `obj` by its place in the vtable. A failing HRESULT raises OSError."""
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        fn = WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(table[index])
        return lambda *a: fn(obj, *a)

    def release(obj):
        if obj:
            table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
            WINFUNCTYPE(c_ulong, c_void_p)(table[2])(obj)

    def com(make):
        """Runs `make` on its own thread in a single-threaded apartment, as the shell's objects want."""
        out = {}

        def run():
            try:
                ole32.CoInitializeEx(None, 2)
            except OSError:
                pass
            try:
                out["value"] = make()
            except BaseException as e:  # handed to the caller
                out["error"] = e
            finally:
                ole32.CoUninitialize()
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join()
        if "error" in out:
            raise out["error"]
        return out.get("value")

    def create(clsid, iid):
        obj = c_void_p()
        ole32.CoCreateInstance(byref(guid(clsid)), None, 1, byref(guid(iid)), byref(obj))
        return obj


def folder(csidl):
    """A shell folder of this user: 0x02 the Start menu's Programs, 0x10 the desktop (wherever OneDrive moved it)."""
    buf = ctypes.create_unicode_buffer(260)
    shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    return buf.value


def start_menu():
    return os.path.join(folder(0x02), "Sim Pilot.lnk")


def desktop():
    return os.path.join(folder(0x10), "Sim Pilot.lnk")


def shortcut(path, target, arguments="", workdir="", icon="", description=""):
    """Writes a .lnk with the shell's own IShellLink."""
    def make():
        link = create("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046")
        files = c_void_p()
        try:
            method(link, 20, c_wchar_p)(target)                    # SetPath
            method(link, 11, c_wchar_p)(arguments)                 # SetArguments
            method(link, 9, c_wchar_p)(workdir)                    # SetWorkingDirectory
            method(link, 7, c_wchar_p)(description)                # SetDescription
            if icon:
                method(link, 17, c_wchar_p, ctypes.c_int)(icon, 0)  # SetIconLocation
            method(link, 0, POINTER(GUID), POINTER(c_void_p))(byref(guid("0000010b-0000-0000-C000-000000000046")), byref(files))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            method(files, 6, c_wchar_p, wintypes.BOOL)(path, True)  # IPersistFile.Save
        finally:
            release(files)
            release(link)
    com(make)


def pick_folder(title, start=None):
    """The shell's folder picker, over the window in front. Returns the folder, or None when cancelled."""
    def make():
        dialog = create("DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7", "d57c7288-d4ad-4768-be02-9d969532d960")
        item, there = c_void_p(), c_void_p()
        try:
            options = wintypes.DWORD()
            method(dialog, 10, POINTER(wintypes.DWORD))(byref(options))
            method(dialog, 9, wintypes.DWORD)(options.value | 0x20 | 0x40 | 0x800)  # pick folders, file system, must exist
            method(dialog, 17, c_wchar_p)(title)
            if start and os.path.isdir(start):
                try:
                    shell32.SHCreateItemFromParsingName(c_wchar_p(start), None, byref(guid("43826d1e-e718-42ee-bc55-a1e261c37bfe")), byref(there))
                    method(dialog, 12, c_void_p)(there)  # SetFolder
                except OSError:
                    pass
            try:
                method(dialog, 3, wintypes.HWND)(user32.GetForegroundWindow())  # Show
            except OSError:
                return None  # cancelled
            method(dialog, 20, POINTER(c_void_p))(byref(item))  # GetResult
            name = c_void_p()
            method(item, 5, wintypes.DWORD, POINTER(c_void_p))(0x80058000, byref(name))  # GetDisplayName, a file system path
            try:
                return ctypes.wstring_at(name.value)
            finally:
                ole32.CoTaskMemFree(name)
        finally:
            release(there)
            release(item)
            release(dialog)
    return com(make)


def register(root, version, size_kb, uninstall, icon):
    """The entry in Settings, Apps, for this user only."""
    values = {"DisplayName": "Sim Pilot", "DisplayVersion": version, "Publisher": "clement75000", "InstallLocation": root,
              "DisplayIcon": icon, "UninstallString": uninstall, "URLInfoAbout": "https://github.com/clement75000/Sim-Pilot",
              "HelpLink": "https://github.com/clement75000/Sim-Pilot"}
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, value in values.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        for name, value in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", int(size_kb))):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)


def unregister():
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass


def registered():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY):
            return True
    except OSError:
        return False


def edge():
    """Microsoft Edge, which shows the launcher as a window of its own. None if it is not there."""
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
                path = winreg.QueryValueEx(k, "")[0]
                if os.path.isfile(path):
                    return path
        except OSError:
            pass
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        path = os.path.join(base or "", "Microsoft", "Edge", "Application", "msedge.exe")
        if base and os.path.isfile(path):
            return path
    return None
