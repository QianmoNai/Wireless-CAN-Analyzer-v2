"""Remove the parts of the frozen PySide6 runtime that CAN Scope never loads.

PyInstaller's PySide6 hooks collect far more than this app uses: every Chromium
UI locale, the DevTools front end, Qt's catalogues for thirty languages, QML
debugging and positioning plug-ins, and (on Linux) the whole QML import tree
with the Qt libraries it pulls in (Quick 3D, Charts, Multimedia, ...).

The app uses Widgets, WebEngine (widgets), WebChannel and Network only, loads no
QML, no PDF and no DevTools, and shows Chinese or English. ``trim`` deletes:

* fixed items: DevTools resources, Chromium locales other than en-US/zh-CN,
  Qt ``.qm`` catalogues other than ``qtbase_zh_CN`` (see ``apply_qt_language``),
  the QML tree, QML debug / positioning / PDF / virtual keyboard plug-ins and the
  PySide6 modules nothing imports (QtOpenGL, QtPositioning, QtQuick, QtQuickWidgets);
* every Qt library that no remaining binary links against, found by reading
  ELF ``DT_NEEDED`` (via the program headers) / PE import tables from the kept executables, Python
  extensions and plug-ins.  If any binary cannot be read, no library is removed.

The packaged smoke test in desktop.yml starts the trimmed app afterwards.
"""
from pathlib import Path
import os
import shutil
import struct

KEEP_LOCALES = {'en-US.pak', 'zh-CN.pak'}
KEEP_CATALOGUES = {'qtbase_zh_CN.qm'}
UNUSED_MODULES = ('QtOpenGL', 'QtPositioning', 'QtQuick', 'QtQuickWidgets')
UNUSED_PLUGINS = ('qmltooling', 'position', 'imageformats/qpdf', 'imageformats/libqpdf',
                  'platforminputcontexts/qtvirtualkeyboardplugin',
                  'platforminputcontexts/libqtvirtualkeyboardplugin')
# Files the app cannot start without; trim() fails the build if one is gone.
REQUIRED = {
    'win32': ('PySide6/Qt6WebEngineCore.dll', 'PySide6/QtWebEngineProcess.exe',
              'PySide6/resources/qtwebengine_resources.pak', 'PySide6/resources/icudtl.dat',
              'PySide6/translations/qtwebengine_locales/en-US.pak', 'PySide6/plugins/platforms/qwindows.dll'),
    'linux': ('PySide6/Qt/lib/libQt6WebEngineCore.so.6', 'PySide6/Qt/libexec/QtWebEngineProcess',
              'PySide6/Qt/resources/qtwebengine_resources.pak', 'PySide6/Qt/resources/icudtl.dat',
              'PySide6/Qt/translations/qtwebengine_locales/en-US.pak', 'PySide6/Qt/plugins/platforms/libqxcb.so'),
}


def elf_needed(data):
    """DT_NEEDED names of a 64-bit little-endian ELF file, or None if they cannot be confirmed.

    The dynamic loader reads the dynamic segment through the program headers,
    so this does too: section headers are optional and may be stripped while
    the file still links against Qt.  A file whose dependencies cannot be
    confirmed returns None, and the caller then keeps every library.
    """
    if data[:4] != b'\x7fELF' or data[4] != 2 or data[5] != 1:
        return None
    try:
        phoff = struct.unpack_from('<Q', data, 0x20)[0]
        phentsize, phnum = struct.unpack_from('<HH', data, 0x36)
        if not phnum or phentsize < 56:
            return None
        # (type, offset, vaddr, filesz) of each program header
        segments = [struct.unpack_from('<I4xQQ8xQ', data, phoff + i * phentsize) for i in range(phnum)]
        dynamic = [s for s in segments if s[0] == 2]  # PT_DYNAMIC
        if not dynamic:
            return []  # statically linked: the loader maps no libraries
        if len(dynamic) > 1:
            return None
        _, offset, _, size = dynamic[0]
        needed, strtab, strsz = [], None, None
        for at in range(offset, offset + size - 15, 16):
            tag, value = struct.unpack_from('<qQ', data, at)
            if tag == 0:  # DT_NULL
                break
            if tag == 1:  # DT_NEEDED
                needed.append(value)
            elif tag == 5:  # DT_STRTAB (a virtual address)
                strtab = value
            elif tag == 10:  # DT_STRSZ
                strsz = value
        else:
            return None  # no DT_NULL: the table is cut short
        if not needed:
            return []
        if strtab is None:
            return None
        base = next((strtab - vaddr + off for kind, off, vaddr, filesz in segments
                     if kind == 1 and vaddr <= strtab < vaddr + filesz), None)  # PT_LOAD
        if base is None:
            return None
        names = []
        for value in needed:
            if strsz is not None and value >= strsz:
                return None
            start = base + value
            end = data.find(b'\0', start)
            if start >= len(data) or end < 0:
                return None
            names.append(data[start:end].decode('utf-8'))
        return names
    except (struct.error, UnicodeDecodeError):
        return None


def pe_imports(data):
    """Imported and delay-loaded DLL names of a PE file, or None if it is not one."""
    if data[:2] != b'MZ':
        return None
    pe = struct.unpack_from('<I', data, 0x3c)[0]
    if data[pe:pe + 4] != b'PE\0\0':
        return None
    count, optional_size = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
    optional = pe + 24
    directories = optional + (112 if struct.unpack_from('<H', data, optional)[0] == 0x20b else 96)
    sections = []
    for i in range(count):
        virtual_size, address, raw_size, raw = struct.unpack_from('<IIII', data, optional + optional_size + 40 * i + 8)
        sections.append((address, max(virtual_size, raw_size), raw))

    def offset(rva):
        for address, size, raw in sections:
            if address <= rva < address + size:
                return rva - address + raw
        raise ValueError(f'RVA {rva:#x} outside sections')

    names = []
    for index, size, name_at in ((1, 20, 12), (13, 32, 4)):  # imports, delay imports
        rva = struct.unpack_from('<I', data, directories + 8 * index)[0]
        if not rva:
            continue
        at = offset(rva)
        while data[at:at + size] != b'\0' * size:
            start = offset(struct.unpack_from('<I', data, at + name_at)[0])
            names.append(data[start:data.index(b'\0', start)].decode('latin-1'))
            at += size
    return names


def _binary_deps(path, platform):
    data = path.read_bytes()
    return (pe_imports if platform == 'win32' else elf_needed)(data)


def _is_binary(path, platform):
    if path.is_symlink() or not path.is_file():
        return False
    name = path.name.lower()
    if platform == 'win32':
        return name.endswith(('.dll', '.pyd', '.exe'))
    with path.open('rb') as handle:
        return handle.read(4) == b'\x7fELF'


def _is_qt_library(path, platform):
    name = path.name
    if platform == 'win32':
        return name.startswith('Qt6') and name.endswith('.dll')
    return name.startswith('libQt6') and '.so' in name


class Trim:
    def __init__(self, output, platform, deps=None):
        self.output = Path(output)
        self.platform = platform
        self.internal = self.output / '_internal'
        self.pyside = self.internal / 'PySide6'
        self.qt = self.pyside / 'Qt' if (self.pyside / 'Qt').is_dir() else self.pyside
        self.deps = deps or (lambda path: _binary_deps(path, platform))
        self.removed = []
        self.saved = 0

    def remove(self, path):
        if path.is_symlink() or path.is_file():
            self.saved += 0 if path.is_symlink() else path.stat().st_size
            path.unlink()
        elif path.is_dir():
            self.saved += sum(p.stat().st_size for p in path.rglob('*') if p.is_file() and not p.is_symlink())
            shutil.rmtree(path)
        else:
            return
        self.removed.append(path.relative_to(self.output).as_posix())

    def fixed(self):
        resources = self.qt / 'resources'
        for name in ('qtwebengine_devtools_resources.pak', 'qtwebengine_devtools_resources.debug.pak'):
            self.remove(resources / name)
        locales = self.qt / 'translations' / 'qtwebengine_locales'
        if (locales / 'en-US.pak').is_file():
            for pak in sorted(locales.glob('*.pak')):
                if pak.name not in KEEP_LOCALES:
                    self.remove(pak)
        for catalogue in sorted((self.qt / 'translations').glob('*.qm')):
            if catalogue.name not in KEEP_CATALOGUES:
                self.remove(catalogue)
        self.remove(self.qt / 'qml')
        plugins = self.qt / 'plugins'
        for item in UNUSED_PLUGINS:
            folder, _, stem = item.partition('/')
            if not stem:
                self.remove(plugins / folder)
                continue
            for path in sorted((plugins / folder).glob(stem + '.*')):
                self.remove(path)
        for module in UNUSED_MODULES:
            for path in sorted(self.pyside.glob(module + '.*')):
                if path.name.split('.')[0] == module:
                    self.remove(path)
        if self.platform == 'win32':
            # Qt's OpenSSL backend is the only user of the -x64 OpenSSL pair
            # (Python's _ssl uses libssl-3.dll); Qt falls back to Schannel.
            self.remove(plugins / 'tls' / 'qopensslbackend.dll')
            for name in ('libssl-3-x64.dll', 'libcrypto-3-x64.dll'):
                if not self._referenced(name, skip=('libssl-3-x64.dll', 'libcrypto-3-x64.dll')):
                    self.remove(self.internal / name)

    def _referenced(self, name, skip=()):
        token = name.encode('ascii')
        for path in self.output.rglob('*'):
            if path.name in skip or not _is_binary(path, self.platform):
                continue
            if token in path.read_bytes():
                return True
        return False

    def unused_libraries(self):
        binaries = [p for p in self.output.rglob('*') if _is_binary(p, self.platform)]
        libraries = {}
        for path in binaries:
            if _is_qt_library(path, self.platform):
                libraries.setdefault(path.name.lower() if self.platform == 'win32' else path.name, path)
        deps = {}
        for path in binaries:
            found = self.deps(path)
            if found is None:
                raise ValueError(f'cannot read imports of {path.relative_to(self.output)}')
            deps[path] = [d.lower() if self.platform == 'win32' else d for d in found]
        reached, stack = set(), [p for p in binaries if not _is_qt_library(p, self.platform)]
        while stack:
            path = stack.pop()
            for name in deps.get(path, ()):
                lib = libraries.get(name)
                if lib is not None and lib not in reached:
                    reached.add(lib)
                    stack.append(lib)
        return sorted((p for p in libraries.values() if p not in reached), key=lambda p: p.name)

    def libraries(self):
        try:
            unused = self.unused_libraries()
        except (ValueError, struct.error, OSError) as error:
            print(f'package_trim: keeping all Qt libraries ({error})')
            return
        for path in unused:
            self.remove(path)
        # PyInstaller links some libraries into _internal; drop links left dangling.
        for path in list(self.output.rglob('*')):
            if path.is_symlink() and not path.exists():
                self.remove(path)

    def check(self):
        missing = [name for name in REQUIRED.get(self.platform, ()) if not (self.internal / name).exists()]
        if missing:
            raise SystemExit('package_trim removed required files: ' + ', '.join(missing))


def trim(output, platform=None, deps=None):
    platform = platform or ('win32' if os.name == 'nt' else 'linux')
    job = Trim(output, platform, deps)
    job.fixed()
    job.libraries()
    job.check()
    print(f'package_trim: removed {len(job.removed)} files/folders, {job.saved / 1e6:.1f} MB')
    return job
