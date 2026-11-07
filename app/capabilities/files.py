from __future__ import annotations

from app.security.sandbox import Sandbox


class FileCapability:
    """Safe file operations constrained to Falcon's sandbox."""

    def __init__(self, root: str = "./data/sandbox"):
        self.sandbox = Sandbox(root)

    def read(self, path: str, *, max_bytes: int = 5_000_000) -> str:
        target = self.sandbox.safe_path(path)
        data = target.read_bytes()
        if len(data) > max_bytes:
            raise ValueError(f"File exceeds the {max_bytes} byte read limit.")
        return data.decode("utf-8")

    def write(self, path: str, content: str, *, approved: bool = False) -> str:
        if not approved:
            raise PermissionError("Writing files requires explicit approval.")
        target = self.sandbox.safe_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(content), encoding="utf-8")
        return str(target)

    def list(self, path: str = ".") -> list[str]:
        target = self.sandbox.safe_path(path)
        if not target.is_dir():
            raise NotADirectoryError(str(target))
        return sorted(str(item.relative_to(self.sandbox.root)) for item in target.iterdir())
