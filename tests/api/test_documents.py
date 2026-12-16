"""GET /cases/{id}/documents/{doc_id}: the stored file, scoped to its case."""

from .support import assert_error


def test_document_is_served_with_its_type(api):
    case_id = api.new_case()
    doc = next(d for d in api.db.list_documents(case_id) if d["content_type"] == "application/pdf")
    r = api.get(f"/cases/{case_id}/documents/{doc['id']}")
    assert r.status_code == 200
    assert r.content == api.storage.get_document(case_id, doc["name"])
    assert r.content.startswith(b"%PDF")
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"] == f'inline; filename="{doc["name"]}"'
    assert "no-store" in r.headers["cache-control"]


def test_a_document_of_another_case_is_404(api):
    a, b = api.new_case(), api.new_case()
    doc_id = api.db.list_documents(a)[0]["id"]
    assert_error(api.get(f"/cases/{b}/documents/{doc_id}"), 404, "document_not_found")


def test_unknown_document_and_case_are_404(api):
    case_id = api.new_case()
    assert_error(api.get(f"/cases/{case_id}/documents/99999"), 404, "document_not_found")
    assert_error(api.get("/cases/case_404/documents/1"), 404, "case_not_found")
    assert_error(api.get(f"/cases/{case_id}/documents/abc"), 422, "invalid_request")


def test_a_row_whose_file_is_gone_is_404(api):
    case_id = api.new_case()
    doc = api.db.list_documents(case_id)[0]
    (api.storage.cases_dir / case_id / "documents" / doc["name"]).unlink()
    assert_error(api.get(f"/cases/{case_id}/documents/{doc['id']}"), 404, "document_not_found")
