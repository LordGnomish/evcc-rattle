import pathlib
import tempfile
import tomllib
import unittest
from check_repository import checked_path, inventory, check_archive
class ScopeTests(unittest.TestCase):
    def test_denies_runtime_paths(self):
        for p in ("../outside","/abspath",".env","nested/creds.key","nested/data.db","nested/model.gguf","bad\nname","a//b"):
            with self.subTest(p=p), self.assertRaises(ValueError): checked_path(p)
    def test_fixture_and_public_sources(self):
        for p in ("src/main.rt","research/case-v1.json","research/main.blood","docs/.env.example","tests/test.py"):
            self.assertEqual(str(checked_path(p)),p)
    def test_inventory_does_not_claim_runtime(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            (root/"src.rt").write_text("synthetic")
            (root/"test.py").write_text("synthetic")
            (root/"pyproject.toml").write_text('[build-system]\nrequires=["setuptools>=61"]\n[project]\ndependencies=[]\n')
            paths=[checked_path(x) for x in ("src.rt","test.py","pyproject.toml")]
            result=inventory(root,paths)
            self.assertEqual(result["languages"]["rattle"],1)
            self.assertEqual(result["python_declared_runtime_dependency_count"],0)
            self.assertEqual(result["python_declared_build_requirement_count"],1)
            self.assertEqual(result["native_compiler_execution"],"not run by source-security workflow")
            self.assertEqual(len(result["dependency_and_compiler_manifest_digests"][0]["sha256"]),64)
    def test_what_builds_the_package_has_one_version(self):
        root=pathlib.Path(__file__).resolve().parents[1]
        asked=[line.split()[0] for line in (root/"requirements.txt").read_text().splitlines() if line and line[0] not in "# "]
        self.assertEqual(asked,tomllib.loads((root/"pyproject.toml").read_text())["build-system"]["requires"])
    def test_archive_missing_or_extra_denied(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);(root/"a.py").write_text("synthetic")
            check_archive(root,[checked_path("a.py")],root)
            with self.assertRaises(ValueError): check_archive(root,[checked_path("a.py"),checked_path("b.py")],root)
            with self.assertRaises(ValueError): check_archive(root,[],root)
    def test_archive_symlink_denied(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);(root/"a").write_text("synthetic");(root/"alias").symlink_to(root/"a")
            with self.assertRaises(ValueError):check_archive(root,[checked_path("a"),checked_path("alias")],root)
if __name__=="__main__":unittest.main()
