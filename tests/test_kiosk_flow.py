import os
import sqlite3
import app as app_module
import pytest

app = app_module.app


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    database_path = tmp_path / "print_jobs.sqlite3"
    monkeypatch.setattr(app_module, "DATABASE_PATH", str(database_path))
    app_module.init_database()


def set_order_data(client):
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "demo.pdf"
        sess["copies"] = 1
        sess["print_type"] = "bw"
        sess["paper_size"] = "a4"
        sess["orientation"] = "portrait"
        sess["pages_per_sheet"] = "1"
        sess["print_sides"] = "single"
        sess["price_per_page"] = 2
        sess["number_of_pages"] = 1
        sess["total_price"] = 2


def start_paid_job(client):
    set_order_data(client)
    response = client.post("/payment")
    assert response.status_code == 302
    with client.session_transaction() as sess:
        return sess["job_id"], sess["passcode"]


def get_job_count():
    with sqlite3.connect(app_module.DATABASE_PATH) as connection:
        return connection.execute("SELECT COUNT(*) FROM print_jobs").fetchone()[0]


def set_verification_session(client, job_id=None, passcode="123456"):
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "demo.pdf"
        sess["payment_status"] = "paid"
        sess["passcode"] = passcode
        if job_id is not None:
            sess["job_id"] = job_id


def test_generated_passcode_has_no_leading_zero(monkeypatch):
    """Generated passcodes should be six digits without leading zeros."""
    import app as app_module

    def fake_randbelow(limit):
        assert limit == 900000
        return 123

    monkeypatch.setattr(app_module.secrets, "randbelow", fake_randbelow)

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["uploaded_filename"] = "demo.pdf"
            sess["copies"] = 1
            sess["print_type"] = "bw"
            sess["paper_size"] = "a4"
            sess["number_of_pages"] = 1
            sess["total_price"] = 2
            sess["payment_status"] = "paid"

        client.post("/payment")
        with client.session_transaction() as sess:
            passcode = sess["passcode"]

    assert len(passcode) == 6
    assert passcode.isdigit()
    assert not passcode.startswith("0")


def test_paid_job_is_persisted_and_retrieved_by_session_job_id():
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["uploaded_filename"] = "demo.pdf"
            sess["copies"] = 2
            sess["print_type"] = "bw"
            sess["paper_size"] = "a4"
            sess["orientation"] = "portrait"
            sess["pages_per_sheet"] = "1"
            sess["print_sides"] = "single"
            sess["price_per_page"] = 2
            sess["number_of_pages"] = 3
            sess["total_price"] = 12

        client.post("/payment")
        with client.session_transaction() as sess:
            job_id = sess["job_id"]
            passcode = sess["passcode"]

        app_module.init_database()
        job = app_module.get_print_job(job_id)
        assert job["job_id"] == job_id
        assert job["passcode"] == passcode
        assert job["filename"] == "demo.pdf"
        assert job["number_of_pages"] == 3
        assert job["copies"] == 2
        assert job["payment_status"] == "paid"
        assert job["passcode_verified"] == 0
        assert job["created_at"]

        client.post("/verify-passcode", data={"passcode": passcode})
        response = client.get("/api/print-job")

    assert response.status_code == 200
    assert response.get_json() == {
        "filename": "demo.pdf",
        "file_path": os.path.join("uploads", "demo.pdf"),
        "number_of_pages": 3,
        "copies": 2,
        "total_printable_pages": 6,
        "print_type": "bw",
        "paper_size": "a4",
        "orientation": "portrait",
        "pages_per_sheet": "1",
        "print_sides": "single",
        "price_per_page": 2,
        "total_price": 12,
        "payment_status": "paid",
        "passcode_verified": True,
        "print_status": "ready",
    }


def test_passcode_verification_updates_persisted_job():
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["uploaded_filename"] = "demo.pdf"
            sess["copies"] = 1
            sess["print_type"] = "bw"
            sess["paper_size"] = "a4"
            sess["price_per_page"] = 2
            sess["number_of_pages"] = 1
            sess["total_price"] = 2

        client.post("/payment")
        with client.session_transaction() as sess:
            job_id = sess["job_id"]
            passcode = sess["passcode"]

        response = client.post("/verify-passcode", data={"passcode": passcode})

    assert response.status_code == 302
    job = app_module.get_print_job(job_id)
    assert job["passcode_verified"] == 1
    assert job["print_status"] == "ready"


def test_payment_retries_duplicate_passcode(monkeypatch):
    generated_values = iter([123, 123, 456])
    monkeypatch.setattr(app_module.secrets, "randbelow", lambda limit: next(generated_values))

    with app.test_client() as client:
        first_job_id, first_passcode = start_paid_job(client)
        second_response = client.post("/payment")
        with client.session_transaction() as sess:
            second_job_id = sess["job_id"]
            second_passcode = sess["passcode"]

    assert second_response.status_code == 302
    assert first_passcode == "100123"
    assert second_passcode == "100456"
    assert first_job_id != second_job_id
    assert app_module.get_print_job(first_job_id) is not None
    assert app_module.get_print_job(second_job_id)["passcode"] == second_passcode


def test_payment_retry_exhaustion_does_not_mark_session_paid(monkeypatch):
    monkeypatch.setattr(app_module.secrets, "randbelow", lambda limit: 321)
    with app.test_client() as client:
        start_paid_job(client)
        calls = 0

        def duplicate_passcode(limit):
            nonlocal calls
            calls += 1
            return 321

        monkeypatch.setattr(app_module.secrets, "randbelow", duplicate_passcode)
        response = client.post("/payment")

        with client.session_transaction() as sess:
            assert "payment_status" not in sess
            assert "job_id" not in sess
            assert "passcode" not in sess

    assert calls == app_module.MAX_PASSCODE_ATTEMPTS
    assert response.status_code == 200
    assert b"unique passcode" in response.data


def test_payment_database_insert_failure_is_not_retried(monkeypatch):
    with app.test_client() as client:
        client.get("/")
        set_order_data(client)
        calls = 0

        def fail_database_connect(*args, **kwargs):
            nonlocal calls
            calls += 1
            raise sqlite3.OperationalError("database unavailable")

        monkeypatch.setattr(app_module.secrets, "randbelow", lambda limit: 123)
        monkeypatch.setattr(app_module.sqlite3, "connect", fail_database_connect)
        response = client.post("/payment")

        with client.session_transaction() as sess:
            assert "payment_status" not in sess
            assert "job_id" not in sess
            assert "passcode" not in sess

    assert calls == 1
    assert response.status_code == 200
    assert b"could not save your print job" in response.data


def test_verification_rejects_missing_job_id():
    with app.test_client() as client:
        set_verification_session(client)
        response = client.post("/verify-passcode", data={"passcode": "123456"})

        with client.session_transaction() as sess:
            assert "passcode_verified" not in sess

    assert response.status_code == 200
    assert b"No valid print job" in response.data


def test_verification_rejects_missing_database_job():
    with app.test_client() as client:
        set_verification_session(client, job_id="missing-job")
        response = client.post("/verify-passcode", data={"passcode": "123456"})

        with client.session_transaction() as sess:
            assert "passcode_verified" not in sess

    assert response.status_code == 200
    assert b"could not be verified" in response.data


def test_verification_rejects_unpaid_database_job():
    with app.test_client() as client:
        job_id, passcode = start_paid_job(client)
        with sqlite3.connect(app_module.DATABASE_PATH) as connection:
            connection.execute(
                "UPDATE print_jobs SET payment_status = ? WHERE job_id = ?",
                ("pending", job_id),
            )

        response = client.post("/verify-passcode", data={"passcode": passcode})

        with client.session_transaction() as sess:
            assert "passcode_verified" not in sess

    assert response.status_code == 200
    assert b"could not be verified" in response.data
    assert app_module.get_print_job(job_id)["passcode_verified"] == 0


def test_verification_rejects_database_passcode_mismatch():
    with app.test_client() as client:
        job_id, passcode = start_paid_job(client)
        with sqlite3.connect(app_module.DATABASE_PATH) as connection:
            connection.execute(
                "UPDATE print_jobs SET passcode = ? WHERE job_id = ?",
                ("654321", job_id),
            )

        response = client.post("/verify-passcode", data={"passcode": passcode})

        with client.session_transaction() as sess:
            assert "passcode_verified" not in sess

    assert response.status_code == 200
    assert b"could not be verified" in response.data


def test_passcode_page_recovers_passcode_from_paid_session_job():
    with app.test_client() as client:
        job_id, passcode = start_paid_job(client)
        with client.session_transaction() as sess:
            sess.pop("passcode")
            sess.pop("payment_status")

        response = client.get("/passcode")

        with client.session_transaction() as sess:
            assert sess["job_id"] == job_id
            assert sess["passcode"] == passcode
            assert sess["payment_status"] == "paid"

    assert response.status_code == 200
    assert passcode.encode() in response.data
    assert b"(no passcode)" not in response.data
    assert get_job_count() == 1


def test_verification_recovers_passcode_from_paid_session_job():
    with app.test_client() as client:
        job_id, passcode = start_paid_job(client)
        with client.session_transaction() as sess:
            sess.pop("passcode")
            sess.pop("payment_status")

        response = client.post("/verify-passcode", data={"passcode": passcode})

        with client.session_transaction() as sess:
            assert sess["job_id"] == job_id
            assert sess["passcode"] == passcode
            assert sess["payment_status"] == "paid"
            assert sess["passcode_verified"] is True

    assert response.status_code == 302
    assert app_module.get_print_job(job_id)["passcode_verified"] == 1
    assert get_job_count() == 1


def test_passcode_recovery_without_job_id_requires_new_order():
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["uploaded_filename"] = "demo.pdf"

        response = client.get("/passcode")
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/verify-passcode")

        response = client.get("/verify-passcode")
        with client.session_transaction() as sess:
            assert "job_id" not in sess
            assert "passcode" not in sess
            assert "payment_status" not in sess

    assert response.status_code == 200
    assert b"start a new order" in response.data


@pytest.mark.parametrize("job_state", ["unpaid", "missing"])
def test_passcode_recovery_rejects_unpaid_or_missing_job(job_state):
    with app.test_client() as client:
        job_id, _ = start_paid_job(client)
        with sqlite3.connect(app_module.DATABASE_PATH) as connection:
            if job_state == "unpaid":
                connection.execute(
                    "UPDATE print_jobs SET payment_status = ? WHERE job_id = ?",
                    ("pending", job_id),
                )
            else:
                connection.execute("DELETE FROM print_jobs WHERE job_id = ?", (job_id,))

        with client.session_transaction() as sess:
            sess.pop("passcode")
            sess.pop("payment_status")

        response = client.get("/passcode")
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/verify-passcode")

        response = client.get("/verify-passcode")
        with client.session_transaction() as sess:
            assert sess["job_id"] == job_id
            assert "passcode" not in sess
            assert "payment_status" not in sess

    assert response.status_code == 200
    assert b"start a new order" in response.data


def test_refreshing_print_completion_returns_home(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "UPLOAD_FOLDER", str(tmp_path))
    document_path = tmp_path / "demo.pdf"
    document_path.write_bytes(b"test document")

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["uploaded_filename"] = document_path.name
            sess["copies"] = 1
            sess["print_type"] = "bw"
            sess["paper_size"] = "a4"
            sess["payment_status"] = "paid"
            sess["passcode_verified"] = True

        print_response = client.post("/print")
        assert print_response.status_code == 302
        completion_response = client.get(print_response.headers["Location"])

        with client.session_transaction() as sess:
            assert list(sess) == []

        refresh_response = client.get(print_response.headers["Location"])

    assert completion_response.status_code == 200
    assert b"Print complete" in completion_response.data
    assert b"Collect your document" in completion_response.data
    assert b"Ready for the next customer" in completion_response.data
    assert refresh_response.status_code == 302
    assert refresh_response.headers["Location"] == "/"
