"""Single-file access for the local editor on POSIX."""

import errno
import os
import re
import secrets
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

LIMIT = 1_048_576


class Conflict(Exception):
    """The current file does not match the editor's snapshot."""


def _linux_label(fd: int) -> bytes | None:
    """Return the label to match, empty for none, or None for read-only."""
    if sys.platform != "linux":
        return None
    try:
        names = os.listxattr(fd)
    except OSError as error:
        return b"" if error.errno in (errno.ENOTSUP, errno.EOPNOTSUPP) else None
    if not names:
        return b""
    if names == ["security.selinux"]:
        try:
            return os.getxattr(fd, "security.selinux") or None
        except OSError:
            return None
    # Other attributes, including POSIX ACLs, require the original editor.
    return None


@dataclass(frozen=True)
class Snapshot:
    """An exact UTF-8 revision, including any byte-order mark."""

    text: str
    mode: int
    group: int
    inode: int
    changed_ns: int
    label: bytes | None

    @property
    def can_replace(self) -> bool:
        """Only offer Save if we can retain the file's protection."""
        return self.label is not None and bool(self.mode & stat.S_IWUSR)

    @property
    def revision(self) -> str:
        """Return the annotation contract's exact source digest."""
        return sha256(self.text.encode()).hexdigest()

    @property
    def newline(self) -> str | None:
        """Use LF for a new first line break and refuse mixed endings."""
        endings = set(re.findall(r"\r\n?|\n", self.text))
        return None if len(endings) > 1 else next(iter(endings), "\n")


@dataclass(frozen=True)
class Document:
    """Pin the directory, allowing editors to replace the opted-in leaf."""

    directory: int
    name: str
    edit: bool

    def read(self) -> Snapshot:
        """Open one regular file without following links or blocking on FIFOs."""
        fd = os.open(
            self.name,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=self.directory,
        )
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_uid != os.getuid()
            ):
                raise ValueError("Choose a regular file you own, without links.")
            data = stream.read(LIMIT + 1)
            if len(data) > LIMIT or b"\0" in data:
                raise ValueError("Choose a text draft up to 1 MiB.")
            label = None
            if self.edit and not info.st_mode & 0o7000:
                if sys.platform == "darwin" and not info.st_flags:
                    label = b""
                elif sys.platform == "linux":
                    label = _linux_label(fd)
            if os.fstat(fd).st_ctime_ns != info.st_ctime_ns:
                raise Conflict
            return Snapshot(
                data.decode("utf-8"),
                stat.S_IMODE(info.st_mode),
                info.st_gid,
                info.st_ino,
                info.st_ctime_ns,
                label,
            )

    def _prepare_metadata(self, fd: int, base: Snapshot) -> None:
        """Check the replacement's access rules before writing any draft bytes."""
        if os.fstat(fd).st_gid != base.group:
            os.fchown(fd, -1, base.group)
        os.fchmod(fd, base.mode)
        if sys.platform == "darwin":
            import ctypes

            # macOS copyfile.h: COPYFILE_ACL | COPYFILE_XATTR. Omit STAT
            # so a concurrent Finder lock cannot make the stage undeletable.
            # Copy from a pinned descriptor, never by following a pathname.
            libc = ctypes.CDLL(None, use_errno=True)
            source = os.open(
                self.name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=self.directory,
            )
            try:
                info = os.fstat(source)
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_ino != base.inode
                    or info.st_uid != os.getuid()
                    or info.st_nlink != 1
                    or info.st_flags
                    or info.st_ctime_ns != base.changed_ns
                ):
                    raise Conflict
                if libc.fcopyfile(source, fd, None, 5) != 0:
                    raise ValueError("Cannot preserve file metadata.")
            finally:
                os.close(source)
        elif _linux_label(fd) != base.label:
            raise ValueError("Cannot preserve file metadata.")
        stage = os.fstat(fd)
        if (
            stage.st_uid != os.getuid()
            or stage.st_gid != base.group
            or stat.S_IMODE(stage.st_mode) != base.mode
        ):
            raise Conflict

    def save(self, revision: str, text: str) -> Snapshot:
        """Serialize companion saves, even across separate preview processes."""
        import fcntl

        fcntl.flock(self.directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            return self._replace(self.read(), revision, text)
        finally:
            fcntl.flock(self.directory, fcntl.LOCK_UN)

    def _replace(self, base: Snapshot, revision: str, text: str) -> Snapshot:
        """Stage UTF-8 bytes and recheck the disk revision before replacement."""
        if revision != base.revision or base.newline is None or not base.can_replace:
            raise Conflict
        if "\0" in text or "\r" in text or not base.mode & stat.S_IWUSR:
            raise ValueError("Cannot save this draft.")
        data = text.replace("\n", base.newline).encode("utf-8")
        if len(data) > LIMIT:
            raise ValueError("Draft too large.")
        stage = ".sleuth-" + secrets.token_hex(16)
        fd = os.open(
            stage,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=self.directory,
        )
        try:
            with os.fdopen(fd, "wb") as stream:
                self._prepare_metadata(fd, base)
                stream.write(data)
                stream.flush()
                os.fsync(fd)
                if self.read() != base or not os.path.samestat(
                    os.fstat(fd),
                    os.stat(stage, dir_fd=self.directory, follow_symlinks=False),
                ):
                    raise Conflict
                os.replace(
                    stage,
                    self.name,
                    src_dir_fd=self.directory,
                    dst_dir_fd=self.directory,
                )
        except BaseException:
            try:
                os.unlink(stage, dir_fd=self.directory)
            except FileNotFoundError:
                pass
            raise
        saved = self.read()
        if saved.text.encode("utf-8") != data:
            raise Conflict
        return saved


@contextmanager
def open_document(path: Path, edit: bool) -> Iterator[Document]:
    """Pin each directory component before looking up its child."""
    if os.name != "posix":
        raise ValueError("The browser companion requires macOS or Linux.")
    path = path.absolute()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(path.anchor, flags)
    try:
        for name in path.parts[1:-1]:
            child = os.open(name, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        parent = os.fstat(directory)
        if edit and (parent.st_uid != os.getuid() or parent.st_mode & 0o022):
            raise ValueError("Edit in a folder you own without shared write access.")
        document = Document(directory, path.name, edit)
        document.read()
        yield document
    finally:
        os.close(directory)
