"""package_trim removes only what the frozen app never loads."""
from pathlib import Path
import os
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'desktop'))
import package_trim  # noqa: E402


def touch(root, name, data=b'x'):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_elf(needed, cut=False):
    """A minimal 64-bit shared object with a PT_DYNAMIC segment and no section headers."""
    import struct
    strtab = b'\0' + b''.join(n.encode() + b'\0' for n in needed)
    offsets, at = [], 1
    for n in needed:
        offsets.append(at)
        at += len(n) + 1
    dynamic_at = 64 + 2 * 56
    entries = [(1, o) for o in offsets] + [(5, 0), (10, len(strtab))]
    if not cut:
        entries.append((0, 0))
    strtab_at = dynamic_at + 16 * len(entries)
    entries = [(5, strtab_at) if tag == 5 else (tag, value) for tag, value in entries]
    dynamic = b''.join(struct.pack('<qQ', tag, value) for tag, value in entries)
    size = strtab_at + len(strtab)
    header = struct.pack('<16sHHIQQQIHHHHHH', b'\x7fELF\x02\x01\x01' + b'\0' * 9, 3, 62, 1, 0, 64, 0, 0, 64, 56, 2, 64, 0, 0)
    load = struct.pack('<IIQQQQQQ', 1, 5, 0, 0, 0, size, size, 0x1000)
    dyn = struct.pack('<IIQQQQQQ', 2, 6, dynamic_at, dynamic_at, dynamic_at, len(dynamic), len(dynamic), 8)
    return header + load + dyn + dynamic + strtab


class FakeLinuxTree(unittest.TestCase):
    """A Linux-layout package with made-up link tables."""

    LINKS = {
        'CAN-Scope': [],
        '_internal/PySide6/QtWebEngineWidgets.abi3.so': ['libQt6WebEngineWidgets.so.6'],
        '_internal/PySide6/QtQuick.abi3.so': ['libQt6Quick.so.6'],
        '_internal/PySide6/Qt/libexec/QtWebEngineProcess': ['libQt6WebEngineCore.so.6'],
        '_internal/PySide6/Qt/lib/libQt6WebEngineWidgets.so.6': ['libQt6WebEngineCore.so.6', 'libQt6Quick.so.6'],
        '_internal/PySide6/Qt/lib/libQt6WebEngineCore.so.6': ['libQt6Core.so.6', 'libc.so.6'],
        '_internal/PySide6/Qt/lib/libQt6Quick.so.6': ['libQt6Core.so.6'],
        '_internal/PySide6/Qt/lib/libQt6Core.so.6': [],
        '_internal/PySide6/Qt/lib/libQt6Charts.so.6': ['libQt6Core.so.6'],
        '_internal/PySide6/Qt/lib/libQt6Pdf.so.6': ['libQt6Core.so.6'],
        '_internal/PySide6/Qt/lib/libicudata.so.73': [],
        '_internal/PySide6/Qt/plugins/platforms/libqxcb.so': ['libQt6Core.so.6'],
        '_internal/PySide6/Qt/plugins/imageformats/libqpdf.so': ['libQt6Pdf.so.6'],
        '_internal/PySide6/Qt/plugins/qmltooling/libqmldbg_tcp.so': ['libQt6Quick.so.6'],
        '_internal/PySide6/Qt/qml/QtCharts/libqtchartsqml2plugin.so': ['libQt6Charts.so.6'],
    }

    def build(self, root):
        for name in self.LINKS:
            touch(root, name, b'\x7fELF' + name.encode())
        for name in ('qtwebengine_resources.pak', 'icudtl.dat', 'qtwebengine_devtools_resources.pak'):
            touch(root, '_internal/PySide6/Qt/resources/' + name)
        for name in ('en-US.pak', 'zh-CN.pak', 'de.pak', 'ja.pak'):
            touch(root, '_internal/PySide6/Qt/translations/qtwebengine_locales/' + name)
        for name in ('qtbase_zh_CN.qm', 'qtbase_de.qm', 'qt_help_ja.qm'):
            touch(root, '_internal/PySide6/Qt/translations/' + name)
        os.symlink('PySide6/Qt/lib/libQt6Charts.so.6', root / '_internal/libQt6Charts.so.6')
        os.symlink('PySide6/Qt/lib/libQt6Core.so.6', root / '_internal/libQt6Core.so.6')

    def deps(self, root):
        def read(path):
            return self.LINKS[path.relative_to(root).as_posix()]
        return read

    @unittest.skipIf(os.name == 'nt', 'symlinks')
    def test_trim(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'CAN-Scope'
            self.build(root)
            package_trim.REQUIRED['test'] = ('PySide6/Qt/lib/libQt6WebEngineCore.so.6',)
            try:
                job = package_trim.trim(root, 'linux', deps=self.deps(root))
            finally:
                package_trim.REQUIRED.pop('test')
            exists = lambda name: (root / '_internal' / name).exists() or (root / '_internal' / name).is_symlink()
            # Kept: everything the app's binaries link to, en-US/zh-CN and the Chinese Qt catalogue.
            for name in ('PySide6/Qt/lib/libQt6WebEngineCore.so.6', 'PySide6/Qt/lib/libQt6Quick.so.6',
                         'PySide6/Qt/lib/libQt6Core.so.6', 'PySide6/Qt/lib/libicudata.so.73', 'libQt6Core.so.6',
                         'PySide6/Qt/plugins/platforms/libqxcb.so', 'PySide6/Qt/resources/qtwebengine_resources.pak',
                         'PySide6/Qt/translations/qtwebengine_locales/en-US.pak',
                         'PySide6/Qt/translations/qtwebengine_locales/zh-CN.pak',
                         'PySide6/Qt/translations/qtbase_zh_CN.qm'):
                self.assertTrue(exists(name), name)
            # Removed: QML tree and the libraries only it used, PDF, QML debugging, DevTools,
            # other languages, unused PySide6 modules and links left dangling.
            for name in ('PySide6/Qt/qml', 'PySide6/Qt/lib/libQt6Charts.so.6', 'libQt6Charts.so.6',
                         'PySide6/Qt/lib/libQt6Pdf.so.6', 'PySide6/Qt/plugins/imageformats/libqpdf.so',
                         'PySide6/Qt/plugins/qmltooling', 'PySide6/QtQuick.abi3.so',
                         'PySide6/Qt/resources/qtwebengine_devtools_resources.pak',
                         'PySide6/Qt/translations/qtwebengine_locales/de.pak',
                         'PySide6/Qt/translations/qtbase_de.qm', 'PySide6/Qt/translations/qt_help_ja.qm'):
                self.assertFalse(exists(name), name)
            self.assertGreater(job.saved, 0)

    @unittest.skipIf(os.name == 'nt', 'symlinks')
    def test_unreadable_binary_keeps_libraries(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'CAN-Scope'
            self.build(root)
            read = self.deps(root)
            deps = lambda path: None if path.name == 'QtWebEngineWidgets.abi3.so' else read(path)
            package_trim.trim(root, 'test', deps=deps)
            self.assertTrue((root / '_internal/PySide6/Qt/lib/libQt6Charts.so.6').exists())
            self.assertFalse((root / '_internal/PySide6/Qt/qml').exists())

    def test_missing_required_file_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'CAN-Scope'
            touch(root, '_internal/PySide6/Qt/resources/qtwebengine_devtools_resources.pak')
            package_trim.REQUIRED['test'] = ('PySide6/Qt/resources/qtwebengine_resources.pak',)
            try:
                with self.assertRaises(SystemExit):
                    package_trim.trim(root, 'test', deps=lambda path: [])
            finally:
                package_trim.REQUIRED.pop('test')


class Readers(unittest.TestCase):
    """The link-table readers work on this machine's own Python binaries."""

    def test_reader_on_python(self):
        if os.name == 'nt':
            dll = Path(sys.base_prefix) / f'python{sys.version_info.major}{sys.version_info.minor}.dll'
            names = [n.lower() for n in package_trim.pe_imports(dll.read_bytes())]
            self.assertIn('kernel32.dll', names)
            self.assertIsNone(package_trim.pe_imports(b'\x7fELF' + b'\0' * 60))
        else:
            import _ctypes
            names = package_trim.elf_needed(Path(_ctypes.__file__).read_bytes())
            if names is None:
                self.skipTest('not a 64-bit ELF Python')
            self.assertIsInstance(names, list)
            self.assertTrue(all('.so' in n for n in names), names)
            self.assertIsNone(package_trim.elf_needed(b'MZ' + b'\0' * 64))


    @unittest.skipIf(os.name == 'nt', 'ELF')
    def test_reader_without_section_headers(self):
        """Stripping the section headers leaves the loader's view, and the reader's, unchanged."""
        import _ctypes
        import struct
        data = bytearray(Path(_ctypes.__file__).read_bytes())
        names = package_trim.elf_needed(bytes(data))
        if names is None:
            self.skipTest('not a 64-bit ELF Python')
        self.assertTrue(names)
        struct.pack_into('<Q', data, 0x28, 0)  # e_shoff
        struct.pack_into('<HH', data, 0x3c, 0, 0)  # e_shnum, e_shstrndx
        self.assertEqual(package_trim.elf_needed(bytes(data)), names)
        self.assertEqual(package_trim.elf_needed(make_elf(['libQt6Core.so.6', 'libc.so.6'])), ['libQt6Core.so.6', 'libc.so.6'])
        self.assertIsNone(package_trim.elf_needed(make_elf(['libQt6Core.so.6'], cut=True)))
        self.assertIsNone(package_trim.elf_needed(make_elf(['libQt6Core.so.6'])[:200]))

    @unittest.skipIf(os.name == 'nt', 'ELF')
    def test_trim_reads_binaries_without_section_headers(self):
        """The real reader: an extension with no section headers still keeps the Qt libraries it links."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            touch(root, 'CAN-Scope', make_elf(['libc.so.6']))
            touch(root, '_internal/PySide6/QtWebEngineWidgets.abi3.so', make_elf(['libQt6WebEngineWidgets.so.6']))
            touch(root, '_internal/PySide6/Qt/lib/libQt6WebEngineWidgets.so.6', make_elf(['libQt6QuickWidgets.so.6']))
            touch(root, '_internal/PySide6/Qt/lib/libQt6QuickWidgets.so.6', make_elf([]))
            touch(root, '_internal/PySide6/Qt/lib/libQt6Charts.so.6', make_elf([]))
            job = package_trim.Trim(root, 'linux')
            job.libraries()
            lib = root / '_internal/PySide6/Qt/lib'
            self.assertTrue((lib / 'libQt6WebEngineWidgets.so.6').exists())
            self.assertTrue((lib / 'libQt6QuickWidgets.so.6').exists())
            self.assertFalse((lib / 'libQt6Charts.so.6').exists())
            # A dynamic table the reader cannot follow keeps every library.
            touch(root, '_internal/PySide6/QtWebEngineWidgets.abi3.so', make_elf(['libQt6WebEngineWidgets.so.6'], cut=True))
            touch(root, '_internal/PySide6/Qt/lib/libQt6Charts.so.6', make_elf([]))
            job = package_trim.Trim(root, 'linux')
            job.libraries()
            self.assertEqual(job.removed, [])


if __name__ == '__main__':
    unittest.main()
