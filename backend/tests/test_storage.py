"""Uploaded files: on local disk by default, in S3-style storage when a bucket is configured."""
import os
from dataclasses import replace

import pytest

from app import storage
from app.core.config import settings


class FakeS3:
    def __init__(self):
        self.objects = {}

    def upload_file(self, path, bucket, key):
        with open(path, "rb") as f:
            self.objects[(bucket, key)] = f.read()

    def download_file(self, bucket, key, path):
        if (bucket, key) not in self.objects:
            raise KeyError(key)
        with open(path, "wb") as f:
            f.write(self.objects[(bucket, key)])

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


@pytest.fixture
def upload(tmp_path):
    path = tmp_path / "abc.pdf"
    path.write_bytes(b"%PDF original")
    return str(path)


@pytest.fixture
def cloud(monkeypatch):
    fake = FakeS3()
    monkeypatch.setattr(storage, "settings", replace(settings, s3_bucket="uploads"))
    monkeypatch.setattr(storage, "_client", lambda: fake)
    return fake


def test_without_a_bucket_the_file_stays_where_it_is(upload):
    stored = storage.keep(upload)
    assert stored == upload
    with storage.local_copy(stored) as path:
        assert open(path, "rb").read() == b"%PDF original"
    assert os.path.exists(upload)
    storage.delete(stored)
    assert not os.path.exists(upload)


def test_with_a_bucket_the_file_moves_there(cloud, upload):
    stored = storage.keep(upload)
    assert stored == "s3://uploads/abc.pdf" and not os.path.exists(upload)
    with storage.local_copy(stored) as path:
        assert path.endswith(".pdf") and open(path, "rb").read() == b"%PDF original"
    assert not os.path.exists(path)                  # the working copy is removed
    storage.delete(stored)
    assert cloud.objects == {}


def test_deleting_what_is_already_gone_is_fine(cloud, upload):
    storage.delete(upload + ".nothing")
    storage.delete("s3://uploads/nothing.pdf")


@pytest.mark.parametrize("stored", ["/nowhere/x.pdf", "s3://uploads/nothing.pdf"])
def test_a_missing_file_is_reported(cloud, stored):
    with pytest.raises(storage.FileMissing):
        with storage.local_copy(stored):
            pass
