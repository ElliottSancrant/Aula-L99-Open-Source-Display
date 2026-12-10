"""Native file choices and the resource-only AULA update handoff."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
EDITOR = "HFD_ISP_TOOL_V1.31.exe"
IMAGE = "UartTFT-II_Flash.bin"


def choose_file(title, description, pattern):
    if os.name != "nt":
        import tkinter
        from tkinter import filedialog
        window = tkinter.Tk()
        window.withdraw()
        try:
            return filedialog.askopenfilename(parent=window, title=title,
                    filetypes=[(description, pattern.replace(";", " "))]) or None
        finally:
            window.destroy()
    from ctypes import wintypes as w

    class OpenFile(ctypes.Structure):
        _fields_ = [("size",w.DWORD),("owner",w.HWND),("instance",w.HINSTANCE),
            ("filter",w.LPCWSTR),("custom",w.LPWSTR),("custom_size",w.DWORD),("index",w.DWORD),
            ("file",w.LPWSTR),("capacity",w.DWORD),("file_title",w.LPWSTR),("title_size",w.DWORD),
            ("initial_dir",w.LPCWSTR),("title",w.LPCWSTR),("flags",w.DWORD),
            ("offset",w.WORD),("ext_offset",w.WORD),("extension",w.LPCWSTR),
            ("data",ctypes.c_ssize_t),("hook",ctypes.c_void_p),("template",w.LPCWSTR),
            ("reserved",ctypes.c_void_p),("dwReserved",w.DWORD),("flags_ex",w.DWORD)]

    buffer = ctypes.create_unicode_buffer(32768)
    dialog = OpenFile()
    dialog.size = ctypes.sizeof(dialog)
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = w.HWND
    dialog.owner = foreground()
    dialog.filter = description + "\0" + pattern + "\0\0"
    dialog.index = 1
    dialog.file = ctypes.cast(buffer, w.LPWSTR)
    dialog.capacity = len(buffer)
    dialog.title = title
    dialog.flags = 0x80000 | 0x1000 | 0x800 | 0x8  # Explorer, existing file/path, keep CWD
    if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(dialog)):
        return buffer.value
    error = ctypes.windll.comdlg32.CommDlgExtendedError()
    if error:
        raise OSError(f"Windows could not display the file picker ({error}).")
    return None


def file_hash(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def vendor_manifest():
    return json.loads((HERE / "studio_vendor_files.json").read_text())


def resource_tool_from_zip(archive, destination):
    """Read the stock distribution as data. Copy the known resource editor only."""
    entries = vendor_manifest()
    if destination.is_dir() and all((destination/name).is_file() and
            file_hash(destination/name) == row["sha256"] for name,row in entries.items()):
        return destination
    if destination.exists():
        raise ValueError("The cached AULA editor files changed. Select your approved resource editor folder.")
    destination.parent.mkdir(parents=True,exist_ok=True)
    temp = Path(tempfile.mkdtemp(dir=destination.parent,prefix="vendor-"))
    try:
        with zipfile.ZipFile(archive) as bundle:
            containers = [i for i in bundle.infolist() if i.file_size == 194_946_048]
            if len(containers) != 1:
                raise ValueError("Select the supported AULA May 2026 distribution.")
            with bundle.open(containers[0]) as source:
                for name, row in sorted(entries.items(),key=lambda item:item[1]["offset"]):
                    source.seek(row["offset"])
                    content = source.read(row["size"])
                    if hashlib.sha256(content).hexdigest() != row["sha256"]:
                        raise ValueError(f"Factory package does not contain the verified {name}.")
                    target = temp/name
                    target.parent.mkdir(exist_ok=True,parents=True)
                    target.write_bytes(content)
                    if os.name == "nt" and target.suffix.lower() in (".exe",".dll"):
                        # Carry Internet-zone review into the normal Windows
                        # launch path for program files taken from the download.
                        Path(str(target)+":Zone.Identifier").write_text("[ZoneTransfer]\r\nZoneId=3\r\n",encoding="ascii")
        temp.rename(destination)
        return destination
    finally:
        if temp.exists():
            shutil.rmtree(temp)


def editor_folder(saved, archive, cache):
    # Reuse an explicitly selected vendor folder or the verified resource tool
    # from the earlier L99 installation on this PC.
    options = [Path(saved)] if saved else []
    options.append(Path(tempfile.gettempdir()) / "L99-Desk-d8d114940f")
    hashes = vendor_manifest()
    for folder in options:
        if all((folder/n).is_file() and file_hash(folder/n)==entry["sha256"] for n,entry in hashes.items()):
            return folder
    if archive and Path(archive).is_file() and Path(archive).suffix.lower() == ".zip":
        return resource_tool_from_zip(archive, cache)
    picked = choose_file("Select AULA’s resource-only screen editor", EDITOR, EDITOR)
    if not picked:
        raise ValueError("No editor selected. Your screen image is available in the build folder.")
    return Path(picked).parent


def stage_editor(source, image, digest, deployments):
    hashes = {n:r["sha256"] for n,r in vendor_manifest().items()}
    # Only stage verified program files; the manufacturer's controller-program
    # BINs are never selected or copied by this workflow.
    for name, expected in hashes.items():
        p = source / name
        if not p.is_file() or file_hash(p) != expected:
            raise ValueError(f"Choose the complete supported AULA resource editor folder. Check {name}.")
    if file_hash(image) != digest:
        raise ValueError("The screen image has changed. Build it again.")
    deployments.mkdir(parents=True, exist_ok=True)
    dest = deployments / digest
    if dest.exists():
        expected_files = {**hashes, IMAGE: digest}
        current = {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()}
        if current == expected_files.keys() and all(file_hash(dest/n)==h for n,h in expected_files.items()):
            return dest
        # A prior tool session may have left a log. Start in a fresh folder
        # instead of reusing or removing anything from that session.
        import uuid
        dest = deployments / (digest+"-"+uuid.uuid4().hex[:10])
    temp = Path(tempfile.mkdtemp(prefix="prepare-", dir=deployments))
    try:
        for name in hashes:
            target = temp / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                # Windows CopyFile preserves NTFS alternate streams, including
                # the download origin Windows uses for its launch checks.
                if not ctypes.windll.kernel32.CopyFileW(str(source/name), str(target), True):
                    raise ctypes.WinError()
            else:
                shutil.copy2(source/name, target)
            if file_hash(target) != hashes[name]:
                raise ValueError("Vendor file changed during staging.")
        shutil.copyfile(image, temp / IMAGE)
        if file_hash(temp / IMAGE) != digest:
            raise ValueError("The staged layout failed verification.")
        temp.rename(dest)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    return dest


def editor_running(pid, deployments):
    if not pid or os.name != "nt":
        return False
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.OpenProcess.restype = w.HANDLE
    handle = kernel.OpenProcess(0x101000, False, pid)
    if not handle:
        return ctypes.get_last_error() == 5
    handle = w.HANDLE(handle)
    try:
        if kernel.WaitForSingleObject(handle,0) != 258:
            return False
        length = w.DWORD(32768)
        path = ctypes.create_unicode_buffer(length.value)
        if not kernel.QueryFullProcessImageNameW(handle,0,path,ctypes.byref(length)):
            return True
        exe = Path(path.value)
        return exe.name.lower()==EDITOR.lower() and exe.resolve().is_relative_to(deployments.resolve())
    finally:
        kernel.CloseHandle(handle)


def launch_editor(folder):
    """Use the normal Windows shell launch path and retain the PID for busy checks."""
    from ctypes import wintypes as w
    class ShellExecuteInfo(ctypes.Structure):
        _fields_ = [("size",w.DWORD),("mask",w.ULONG),("hwnd",w.HWND),("verb",w.LPCWSTR),
            ("file",w.LPCWSTR),("params",w.LPCWSTR),("directory",w.LPCWSTR),("show",ctypes.c_int),
            ("instance",w.HINSTANCE),("item",w.LPVOID),("class_name",w.LPCWSTR),("key",w.HKEY),
            ("hot_key",w.DWORD),("icon",w.HANDLE),("process",w.HANDLE)]
    info = ShellExecuteInfo()
    info.size = ctypes.sizeof(info)
    info.mask = 0x40 | 0x100  # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    info.verb, info.file, info.directory, info.show = "open", str(folder/EDITOR), str(folder), 1
    shell = ctypes.WinDLL("shell32",use_last_error=True)
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not info.process:
        raise OSError("Windows did not return an updater process. Check for an open AULA window.")
    handle = w.HANDLE(info.process)
    try:
        return ctypes.windll.kernel32.GetProcessId(handle)
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)
