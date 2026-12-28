"""The uploaded file is kept, and only its owner can get it back."""
import app.main as main
from app import auth, storage
from tests.test_api import KEY, env  # noqa: F401  (fixture)

OTHER = {"Authorization": "Bearer " + auth.make_token(2)}
PDF = b"%PDF-1.4 original bytes"


def upload(client, name="chalan.pdf", data=PDF):
    r = client.post("/documents", files=[("files", (name, data, "application/pdf"))], headers=KEY)
    return r.json()["accepted"][0]["id"]


def test_the_owner_gets_the_same_bytes_back(env):
    client = env[0]
    doc = upload(client)
    r = client.get(f"/documents/{doc}/file", headers=KEY)
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "chalan.pdf" in r.headers["content-disposition"]


def test_another_person_cannot(env):
    client = env[0]
    doc = upload(client)
    assert client.get(f"/documents/{doc}/file", headers=OTHER).status_code == 404
    assert client.get(f"/documents/{doc}/file").status_code == 401


def test_a_bangla_file_name_does_not_break_the_download(env):
    client = env[0]
    doc = upload(client, "চালান.pdf")
    r = client.get(f"/documents/{doc}/file", headers=KEY)
    assert r.status_code == 200 and "filename*=UTF-8''%E0%A6%9A" in r.headers["content-disposition"]


def test_a_file_that_is_gone_is_said_to_be_gone(env):
    client, fake, _ = env
    doc = upload(client)
    storage.delete(fake.docs[doc]["stored_path"])
    r = client.get(f"/documents/{doc}/file", headers=KEY)
    assert r.status_code == 404 and "no longer stored" in r.json()["detail"]


def test_a_file_that_cannot_be_stored_is_rejected_and_not_recorded(env, monkeypatch):
    client, fake, queued = env

    def broken(path):
        raise OSError("bucket unreachable")

    monkeypatch.setattr(main.storage, "keep", broken)
    r = client.post("/documents", files=[("files", ("a.pdf", PDF, "application/pdf"))], headers=KEY)
    assert r.status_code == 400 and "could not be stored" in r.json()["detail"]["rejected"][0]["error"]
    assert fake.docs == {} and queued == []
