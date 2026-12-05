"""Cross-platform path regression for offline historical evidence verification."""
import runpy
import tempfile
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath


class HistoricalManifestPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        script = Path(__file__).resolve().parents[1] / "runs/grok-openrouter-final/verify_results.py"
        cls.resolve_path = staticmethod(runpy.run_path(str(script))["manifest_path"])

    def test_manifest_separators_on_both_platforms(self):
        for base in (PurePosixPath("/benchmark"), PureWindowsPath("C:/benchmark")):
            for entry in (r"src\build_dataset.py", "src/build_dataset.py"):
                with self.subTest(base=str(base), entry=entry):
                    self.assertEqual(self.resolve_path(base, entry), base / "src" / "build_dataset.py")

    def test_manifest_entry_reads_native_file(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "src").mkdir()
            content = b"historical bytes\r\n"
            (base / "src" / "build_dataset.py").write_bytes(content)
            for entry in (r"src\build_dataset.py", "src/build_dataset.py"):
                with self.subTest(entry=entry):
                    self.assertEqual(self.resolve_path(base, entry).read_bytes(), content)
