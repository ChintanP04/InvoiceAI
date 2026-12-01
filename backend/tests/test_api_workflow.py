from __future__ import annotations

import io
from fastapi.testclient import TestClient

from app.main import app


def test_end_to_end_api_workflow():
    with TestClient(app) as client:
        # Reset demo state cleanly
        reset_resp = client.post("/api/demo/reset")
        assert reset_resp.status_code == 200

        # 1. Health check
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["database_ok"] is True
        assert health["ocr_available"] is True
        assert health["sample_count"] == 6

        # 2. Procurement & Rules endpoints
        assert len(client.get("/api/vendors").json()) == 5
        assert len(client.get("/api/purchase-orders").json()) == 5
        assert len(client.get("/api/samples").json()) == 6
        rules = client.get("/api/rules").json()
        assert rules["amount_tolerance_percent"] == 2.0

        # 3. Run all 4 primary demo scenarios synchronously and verify decisions
        # 3a. Valid happy path -> APPROVED
        r1 = client.post("/api/runs/demo/valid_happy_path?sync=true")
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["decision"] == "APPROVED"
        assert d1["status"] == "COMPLETED"
        assert len(d1["stage_logs"]) == 9
        assert all(s["status"] in {"COMPLETED", "WARNING"} for s in d1["stage_logs"])

        # 3b. Over PO tolerance -> REVIEW_REQUIRED
        r2 = client.post("/api/runs/demo/over_po_tolerance?sync=true")
        assert r2.status_code == 200
        assert r2.json()["decision"] == "REVIEW_REQUIRED"

        # 3c. Missing fields -> REVIEW_REQUIRED
        r3 = client.post("/api/runs/demo/missing_fields?sync=true")
        assert r3.status_code == 200
        assert r3.json()["decision"] == "REVIEW_REQUIRED"

        # 3d. Duplicate invoice -> REJECTED
        r4 = client.post("/api/runs/demo/duplicate_invoice?sync=true")
        assert r4.status_code == 200
        d4 = r4.json()
        assert d4["decision"] == "REJECTED"
        assert d4["is_duplicate"] is True
        assert d4["duplicate_of_run_id"] == "run-baseline-inv-2026-0891"

        # 4. Upload a corrupted PDF -> REJECTED gracefully (no 500 crash)
        bad_upload = client.post(
            "/api/runs/upload?sync=true",
            files={"file": ("broken.pdf", io.BytesIO(b"corrupt bytes"), "application/pdf")},
        )
        assert bad_upload.status_code == 200
        bad_data = bad_upload.json()
        assert bad_data["decision"] == "REJECTED"
        assert bad_data["error_message"] is not None

        # 5. Reject non-PDF upload cleanly with 400
        non_pdf = client.post(
            "/api/runs/upload?sync=true",
            files={"file": ("notes.txt", io.BytesIO(b"hello"), "text/plain")},
        )
        assert non_pdf.status_code == 400

        # 6. Dashboard stats & History filtering
        dash = client.get("/api/dashboard").json()
        assert dash["total_runs"] >= 6
        assert dash["approved_count"] >= 2
        assert dash["review_required_count"] >= 2
        assert dash["rejected_count"] >= 2

        rejected_list = client.get("/api/runs?decision=REJECTED").json()
        assert len(rejected_list) >= 2
        assert all(r["decision"] == "REJECTED" for r in rejected_list)

        # 7. PDF file download & SSE snapshot
        pdf_resp = client.get(f"/api/runs/{d1['id']}/pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"

        sse_resp = client.get(f"/api/runs/{d1['id']}/events")
        assert sse_resp.status_code == 200
        assert "event: snapshot" in sse_resp.text

        # Reset demo state at the end so local DB starts clean for manual UI testing
        assert client.post("/api/demo/reset").status_code == 200
