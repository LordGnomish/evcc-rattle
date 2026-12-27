import io
import pathlib
import subprocess
import tarfile
import tempfile
import unittest
from check_repository import check_archive, checked_path

class ArchiveContent(unittest.TestCase):
    def fixture(self, attributes):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d); source=root/"source"; archive=root/"archive"; source.mkdir(); archive.mkdir()
            def git(*args):
                return subprocess.run(["git","-C",str(source),*args],check=True,capture_output=True).stdout
            git("init","-q");git("config","user.name","Synthetic QA");git("config","user.email","fixture@example.invalid")
            (source/".gitattributes").write_text(attributes)
            (source/"fixture.rt").write_text("// synthetic $Format:%H$\n")
            git("add","--all");git("commit","-qm","fixture")
            paths=[checked_path(p) for p in (".gitattributes","fixture.rt")]
            with tarfile.open(fileobj=io.BytesIO(git("archive","--format=tar","HEAD"))) as tf:
                for member in tf.getmembers():
                    self.assertTrue(member.isfile());self.assertIn(member.name,{str(p) for p in paths})
                    (archive/member.name).write_bytes(tf.extractfile(member).read())
            if "export-subst" in attributes:
                self.assertNotEqual((archive/"fixture.rt").read_bytes(),(source/"fixture.rt").read_bytes())
            check_archive(archive,paths,source)
    def test_exact_archive(self):
        self.fixture("")
    def test_export_ignore_denied(self):
        with self.assertRaises(ValueError):self.fixture("fixture.rt export-ignore\n")
    def test_export_subst_denied(self):
        with self.assertRaises(ValueError):self.fixture("fixture.rt export-subst\n")

if __name__=="__main__":unittest.main()
