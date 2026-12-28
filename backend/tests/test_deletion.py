"""Deleting a document or a whole account removes the records and the files."""
import os

import app.main as main
from fakes import sample_invoice
from tests.test_accounts import bearer, env, signup  # noqa: F401  (fixture)

PASSWORD = "correct horse"


def upload(c, who, name="a.pdf"):
    r = c.post("/documents", files=[("files", (name, b"%PDF-1.4 " + name.encode(), "application/pdf"))], headers=who)
    return r.json()["accepted"][0]["id"]


def two_people(c):
    ana = bearer(signup(c))
    ben = bearer(signup(c, email="ben@example.com"))
    return ana, ben


def test_deleting_a_document_removes_its_file_and_records(env):
    c, fake, _ = env
    ana, _ = two_people(c)
    doc = upload(c, ana)
    fake.set_status(doc, "done")
    fake.invoices[1] = dict(sample_invoice(), id=1, document_id=doc)
    path = fake.docs[doc]["stored_path"]
    assert c.delete(f"/documents/{doc}", headers=ana).status_code == 204
    assert not os.path.exists(path) and doc not in fake.docs and fake.invoices == {}
    assert c.get(f"/documents/{doc}", headers=ana).status_code == 404


def test_nobody_else_can_delete_it(env):
    c, fake, _ = env
    ana, ben = two_people(c)
    doc = upload(c, ana)
    assert c.delete(f"/documents/{doc}", headers=ben).status_code == 404
    assert c.delete(f"/documents/{doc}").status_code == 401
    assert doc in fake.docs and os.path.exists(fake.docs[doc]["stored_path"])


def test_a_document_being_read_cannot_be_deleted_yet(env):
    c, fake, _ = env
    ana, _ = two_people(c)
    doc = upload(c, ana)
    fake.set_status(doc, "processing")
    assert c.delete(f"/documents/{doc}", headers=ana).status_code == 409
    assert doc in fake.docs


def test_if_the_file_cannot_be_removed_the_record_stays(env, monkeypatch):
    c, fake, _ = env
    ana, _ = two_people(c)
    doc = upload(c, ana)

    def broken(stored):
        raise OSError("bucket unreachable")

    monkeypatch.setattr(main.storage, "delete", broken)
    assert c.delete(f"/documents/{doc}", headers=ana).status_code == 502
    assert c.post("/auth/delete-account", json={"password": PASSWORD}, headers=ana).status_code == 502
    assert doc in fake.docs and len(fake.users) == 2


def test_deleting_an_account_needs_the_password(env):
    c, fake, _ = env
    ana, _ = two_people(c)
    r = c.post("/auth/delete-account", json={"password": "wrong password"}, headers=ana)
    assert r.status_code == 403 and len(fake.users) == 2


def test_deleting_an_account_removes_only_that_persons_data_and_ends_the_session(env):
    c, fake, _ = env
    ana, ben = two_people(c)
    mine, theirs = upload(c, ana), upload(c, ben, "b.pdf")
    fake.save_profile(1, "Ana Traders", "0001112220101")
    path = fake.docs[mine]["stored_path"]
    assert c.post("/auth/delete-account", json={"password": PASSWORD}, headers=ana).status_code == 204
    assert not os.path.exists(path) and list(fake.docs) == [theirs] and list(fake.users) == [2]
    assert fake.profiles == {}
    for request in (c.get("/auth/me", headers=ana), c.get("/documents", headers=ana)):
        assert request.status_code == 401
    assert c.get("/documents", headers=ben).status_code == 200


def test_password_guesses_on_deletion_are_limited(env):
    c, _, _ = env
    ana, _ = two_people(c)
    codes = [c.post("/auth/delete-account", json={"password": "nope nope"}, headers=ana).status_code for _ in range(7)]
    assert codes == [403] * 5 + [429] * 2
