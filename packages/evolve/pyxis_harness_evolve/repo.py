from __future__ import annotations

import contextlib
from datetime import datetime
from pathlib import Path

from dulwich.objects import Blob, Commit, ObjectID, Tree
from dulwich.refs import Ref
from dulwich.repo import Repo as GitRepo

from .model import Actor, File, Files, Kind

AUTHOR: dict[Actor, str] = {"agent": "agent", "user": "user"}
EMAIL = "evolve@pyxis-harness.invalid"
FILE, EXECUTABLE, DIRECTORY = 0o100644, 0o100755, 0o040000


def head_ref(kind: Kind, object_id: str) -> str:
    return f"refs/heads/{kind}/{object_id}"


def version_ref(kind: Kind, object_id: str, version: int) -> str:
    return f"refs/evolve/{kind}/{object_id}/v{version}"


def record_ref(kind: Kind, object_id: str, record: str) -> str:
    return f"refs/evolve/{kind}/{object_id}/c/{record}"


class Repo:
    """
    Contents as git objects in a bare repository.

    | ref                                     | points at                                  |
    |-----------------------------------------|--------------------------------------------|
    | `refs/heads/<kind>/<id>`                | the effective version                      |
    | `refs/evolve/<kind>/<id>/v<n>`          | version n                                  |
    | `refs/evolve/<kind>/<id>/c/<record>`    | the content of a record, effective or not  |
    """

    def __init__(self, path: Path) -> None:
        if (path / "HEAD").exists():
            self.git = GitRepo(str(path))
        else:
            path.mkdir(parents=True, exist_ok=True)
            self.git = GitRepo.init_bare(str(path))

    def close(self) -> None:
        self.git.close()

    def _tree(self, files: list[tuple[str, File]]) -> ObjectID:
        tree = Tree()
        directories: dict[str, list[tuple[str, File]]] = {}
        for path, file in files:
            name, _, rest = path.partition("/")
            if rest:
                directories.setdefault(name, []).append((rest, file))
                continue
            blob = Blob.from_string(file.content)
            self.git.object_store.add_object(blob)
            tree.add(name.encode(), EXECUTABLE if file.executable else FILE, blob.id)
        for name, children in directories.items():
            tree.add(name.encode(), DIRECTORY, self._tree(children))
        self.git.object_store.add_object(tree)
        return tree.id

    def commit(self, files: Files, *, parent: str | None, message: str, actor: Actor, time: datetime) -> str:
        """Store one complete content as a commit on ``parent``; returns the commit id."""
        commit = Commit()
        commit.tree = self._tree(list(files.items()))
        commit.parents = [ObjectID(parent.encode())] if parent else []
        commit.author = commit.committer = f"{AUTHOR[actor]} <{EMAIL}>".encode()
        commit.author_time = commit.commit_time = int(time.timestamp())
        commit.author_timezone = commit.commit_timezone = 0
        commit.encoding = b"UTF-8"
        commit.message = f"{message}\n".encode()
        self.git.object_store.add_object(commit)
        return commit.id.decode()

    def _read(self, tree_id: ObjectID, prefix: str, out: Files) -> None:
        tree = self.git[tree_id]
        assert isinstance(tree, Tree)
        for entry in tree.items():
            path = f"{prefix}/{entry.path.decode()}" if prefix else entry.path.decode()
            if entry.mode == DIRECTORY:
                self._read(entry.sha, path, out)
                continue
            blob = self.git[entry.sha]
            if isinstance(blob, Blob):
                out[path] = File(blob.data, entry.mode == EXECUTABLE)

    def read(self, commit: str) -> Files:
        """The complete content of a commit."""
        found = self.git[ObjectID(commit.encode())]
        assert isinstance(found, Commit)
        files: Files = {}
        self._read(found.tree, "", files)
        return files

    def set_ref(self, ref: str, commit: str) -> None:
        self.git.refs[Ref(ref.encode())] = ObjectID(commit.encode())

    def delete_ref(self, ref: str) -> None:
        with contextlib.suppress(KeyError):
            del self.git.refs[Ref(ref.encode())]
