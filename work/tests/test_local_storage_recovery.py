import io
import json
import tarfile

import pytest

from scripts import local_storage_recovery as recovery


def test_local_data_round_trip_and_refuses_overwrite(tmp_path):
    source = tmp_path / "source"
    (source / "uploads").mkdir(parents=True)
    (source / "generated").mkdir()
    (source / "uploads" / "file.txt").write_text("saved document", encoding="utf-8")
    (source / "generated" / "empty.txt").write_bytes(b"")
    archive = tmp_path / "backup.tar.gz"
    record = recovery.backup(source, archive)
    assert record["entries"] == 4
    assert recovery.verify(archive)["sha256"] == record["sha256"]
    with pytest.raises(FileExistsError):
        recovery.backup(source, archive)
    target = tmp_path / "restored"
    with pytest.raises(ValueError):
        recovery.restore(archive, target)
    recovery.restore(archive, target, confirm_empty=True)
    assert (target / "uploads" / "file.txt").read_text(encoding="utf-8") == "saved document"
    with pytest.raises(FileExistsError):
        recovery.restore(archive, target, confirm_empty=True)


@pytest.mark.parametrize("entry_name", ["../outside.txt", "C:/outside.txt", "folder\\outside.txt"])
def test_rejects_archive_path_traversal(tmp_path, entry_name):
    archive = tmp_path / "malicious.tar.gz"
    with tarfile.open(archive, "w:gz") as output:
        payload = b"bad"
        item = tarfile.TarInfo(entry_name)
        item.size = len(payload)
        output.addfile(item, io.BytesIO(payload))
    manifest = {"format": "falcon-local-data-tar-gzip", "entries": 1,
                "bytes": archive.stat().st_size, "sha256": recovery._digest(archive)}
    archive.with_suffix(".gz.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        recovery.restore(archive, tmp_path / "target", confirm_empty=True)
    assert not (tmp_path / "outside.txt").exists()
