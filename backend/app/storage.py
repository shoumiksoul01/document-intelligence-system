"""Where uploaded files are kept.

By default they stay in STORAGE_DIR on the server's own disk. Hosts such as Render's free plan empty that disk on every
restart, so when STORAGE_S3_BUCKET is set each file is moved to S3-style storage instead. A document remembers where its
file is (`stored_path`): a local path, or `s3://bucket/key`.
"""
import os
import tempfile
from contextlib import contextmanager
from functools import lru_cache

from app.core.config import settings


class FileMissing(Exception):
    """The original file is not there any more, or cannot be fetched."""


@lru_cache(maxsize=1)
def _client():
    import boto3                                      # only needed, and only loaded, when a bucket is configured
    from botocore.config import Config
    return boto3.client(
        "s3", endpoint_url=settings.s3_endpoint or None, region_name=settings.s3_region or None,
        aws_access_key_id=settings.s3_access_key_id or None,
        aws_secret_access_key=settings.s3_secret_access_key or None,
        config=Config(s3={"addressing_style": "path"}, request_checksum_calculation="when_required",
                      response_checksum_validation="when_required"))


def _split(stored: str) -> tuple:
    bucket, _, key = stored[len("s3://"):].partition("/")
    return bucket, key


def keep(path: str) -> str:
    """Take over a freshly uploaded local file. Returns what to save as the document's stored_path."""
    if not settings.s3_bucket:
        return path
    key = os.path.basename(path)
    _client().upload_file(path, settings.s3_bucket, key)
    os.remove(path)
    return f"s3://{settings.s3_bucket}/{key}"


@contextmanager
def local_copy(stored: str):
    """A path on this machine holding the file, for as long as the block runs."""
    if not stored.startswith("s3://"):
        if not os.path.exists(stored):
            raise FileMissing("The original file is no longer stored.")
        yield stored
        return
    bucket, key = _split(stored)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, os.path.basename(key))
        try:
            _client().download_file(bucket, key, path)
        except Exception as e:
            raise FileMissing("The original file could not be fetched from storage.") from e
        yield path


def delete(stored: str):
    """Remove the file. Removing one that is already gone is not an error."""
    if stored.startswith("s3://"):
        bucket, key = _split(stored)
        _client().delete_object(Bucket=bucket, Key=key)
    elif os.path.exists(stored):
        os.remove(stored)
