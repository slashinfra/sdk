import pathlib

from .fixture import ID


class ExecFilesMixin:
    def test_recursive_roundtrip(self):
        import io, tarfile
        directory = pathlib.Path(self.home.name)/'source'
        directory.mkdir()
        (directory/'test.txt').write_bytes(b'tree bytes')
        archive = b''
        def route(method,path,body):
            nonlocal archive
            if method == 'PUT': archive = body
            if method == 'GET': return 200,{},archive
            return 200,{'X-Exit-Code':'0'},b''
        self.server.route = route
        self.run_cli('svm', 'cp','-r',str(directory),ID+':tree')
        with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
            member = next(name for name in tree.getnames() if name.endswith('test.txt'))
            self.assertEqual(tree.extractfile(member).read(),b'tree bytes')
        destination = pathlib.Path(self.home.name)/'destination'
        self.run_cli('svm', 'cp','-r',ID+':tree',str(destination))
        self.assertEqual((destination/'test.txt').read_bytes(),b'tree bytes')
