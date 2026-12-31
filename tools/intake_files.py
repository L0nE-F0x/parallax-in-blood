"""The files that one import may read: the named file, and what lies beside it or in the same ZIP archive.

Runs in the offline worker of tools/intake.py. Names inside a file never become paths by themselves. They are only
compared with a list of what is there.
"""
from contextlib import contextmanager
import os
import re
import stat
import struct
import zipfile
import zlib

LIMIT = 256 << 20      # everything one import reads
ONE = 128 << 20        # one file
LISTED = 4096


def check(ok, message):
    if not ok:
        raise ValueError(message)


def shown(name):
    """A file name that is safe in an answer."""
    return re.sub(r"[^ -~]+", "?", str(name))[-100:]


class Folder:
    """Regular files below a directory, opened without following links."""

    def __init__(self, root):
        self.root, self.sizes = root, {}
        todo = [("", 0)]
        while todo and len(self.sizes) < LISTED:
            folder, deep = todo.pop(0)
            try:
                rows = sorted(os.scandir(os.path.join(root, folder)), key=lambda e: e.name)
            except OSError:
                continue
            for e in rows:
                name = f"{folder}/{e.name}".lstrip("/")
                if e.name.startswith(".") or e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False):
                    if deep < 4:
                        todo.append((name, deep + 1))
                elif e.is_file(follow_symlinks=False) and len(self.sizes) < LISTED:
                    self.sizes[name] = e.stat(follow_symlinks=False).st_size

    def read(self, name, limit):
        with open_source(self.root, name, limit) as (f, size):
            data = f.read(limit + 1)
            check(len(data) == size, f"{shown(name)} changed during the import. Try again.")
            return data


@contextmanager
def open_source(root, name, limit=ONE):
    """Same bounds for probing and reading. A pipe or a link must never reach a converter."""
    check("\\" not in name, "Choose a file inside the import folder.")
    parts = name.split("/")
    check(all(part not in ("", ".", "..") and "\0" not in part and not os.path.splitdrive(part)[0] for part in parts), "Choose a file inside the import folder.")
    fd = None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        if os.open in os.supports_dir_fd and hasattr(os, "O_DIRECTORY"):
            fd = os.open(root, flags | os.O_DIRECTORY)
            for part in parts[:-1]:
                child = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = child
            stream = os.fdopen(os.open(parts[-1], flags, dir_fd=fd), "rb")
        else:
            # Platforms without relative descriptor opens still need the
            # header check for sound, text and image imports.
            path = os.path.join(root, *parts)
            check(os.path.realpath(path) == os.path.abspath(path), "Choose a local file without links.")
            original = os.lstat(path)
            check(stat.S_ISREG(original.st_mode), "Choose a regular file.")
            stream = os.fdopen(os.open(path, flags), "rb")
        with stream as f:
            if fd is None:
                check(os.path.samestat(original, os.fstat(f.fileno())), "The file changed during import. Try again.")
            info = os.fstat(f.fileno())
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"Use a regular file. {shown(name)} is a link or a special file.")
            check(info.st_size, f"File {shown(name)} is empty. Export or download it again.")
            check(info.st_size <= limit, f"File {shown(name)} has {info.st_size:,} bytes. The most is {limit:,}.")
            yield f, info.st_size
    except OSError:
        raise ValueError(f"File {shown(name)} cannot be opened. Check that it is there and is no link.") from None
    finally:
        if fd is not None:
            os.close(fd)


class Archive:
    """The files of a ZIP, read from memory. Nothing is ever unpacked to a path."""

    def __init__(self, stream):
        try:
            self.zip = zipfile.ZipFile(stream)
            rows = self.zip.infolist()
        except (zipfile.BadZipFile, ValueError, NotImplementedError, struct.error, EOFError, OverflowError):
            raise ValueError("The ZIP archive is damaged or cut off. Download it again.") from None
        check(len(rows) <= LISTED, f"The ZIP archive holds {len(rows)} files. The most is {LISTED}.")
        self.rows, self.sizes, self.unsafe, self.hidden = {}, {}, [], 0
        for row in rows:
            name = row.filename.replace("\\", "/")
            parts = name.split("/")
            if row.is_dir() or not parts[-1]:
                continue
            if ".." in parts or "" in parts or re.match(r"[A-Za-z]:", name):
                self.unsafe.append(name)       # ../../x, /etc/x or C:/x: never what a person packs.
                continue
            if any(p.startswith((".", "__MACOSX")) for p in parts) or len(name) > 400:
                self.hidden += 1
                continue
            self.rows[name], self.sizes[name] = row, row.file_size

    def read(self, name, limit):
        row = self.rows[name]
        check(not row.flag_bits & 1, "The ZIP archive has a password. Unpack it first.")
        check(0 < row.file_size <= limit, f"{shown(name)} in the archive is empty or larger than {limit >> 20} MiB.")
        try:
            with self.zip.open(row) as f:
                data = f.read(row.file_size + 1)
            check(len(data) == row.file_size, "")
            return data
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, ValueError, OSError):
            raise ValueError(f"The file {shown(name)} in the ZIP archive is damaged. Download the archive again.") from None


class Beside:
    """Finds and reads what a model names. Keeps the exact bytes of all it read."""

    def __init__(self, store, name):
        self.store, self.name, self.read_files, self.left = store, name, {}, LIMIT
        self.home = name.rpartition("/")[0]
        self.lower = {}
        for path in sorted(store.sizes):
            self.lower.setdefault(path.rpartition("/")[2].lower(), []).append(path)

    def get(self, name):
        if name not in self.read_files:
            data = self.store.read(name, min(ONE, max(self.left, 1)))
            self.left -= len(data)
            self.read_files[name] = data
        return self.read_files[name]

    def near(self, path):
        """Sort key: the same folder first, then folders named after the model, then the rest."""
        folder, stem = path.rpartition("/")[0], self.name.rpartition("/")[2].rpartition(".")[0].lower()
        own = folder == self.home
        words = folder.lower().rsplit("/", 1)[-1]
        return not own, words not in (stem, stem + ".fbm", "textures", "texture", "maps", "tex", "images"), \
            not folder.startswith(self.home), path.count("/"), path

    def find(self, asked, others=()):
        """The path of a file that a model asks for by any kind of path, or None.

        `others` are endings that may stand in: people convert their pictures and leave the names in the model."""
        parts = [p for p in re.split(r"[\\/]+", str(asked).strip().strip('"')) if p not in ("", ".")]
        if not parts:
            return None
        folder = self.home.split("/") if self.home else []
        for part in parts:
            folder = folder[:-1] if part == ".." else [*folder, part]
        exact = "/".join(folder)
        if exact in self.store.sizes:
            return exact
        leaf = parts[-1].lower()
        found = self.lower.get(leaf, [])
        if not found:
            stem = leaf.rpartition(".")[0] or leaf
            found = [p for end in others for p in self.lower.get(f"{stem}.{end}", [])]
        return min(found, key=self.near) if found else None

    def siblings(self, path):
        """The names in the same folder."""
        folder = path.rpartition("/")[0]
        return [p for p in self.store.sizes if p.rpartition("/")[0] == folder]
