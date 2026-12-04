"""Tests for job API endpoints."""

import asyncio
from datetime import datetime

import httpx
import pytest
from .conftest import VIDEO_ROOT
from sqlalchemy import select
from app.config import settings
from app.database import AsyncSessionLocal
from app.models.job import Job


class TestCreateJob:
    def test_create_job_with_preset(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
            "preset_id": 1,
        }
        response = seeded_client.post("/api/jobs", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert len(data["job_ids"]) == 1

    def test_create_job_with_settings_only(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
            "settings": {
                "crf": 28,
                "encoder_preset": 4,
                "svt_params": "tune=0",
                "audio_bitrate": "96k",
                "skip_crop_detect": False,
                "max_resolution": 1080,
            },
        }
        response = seeded_client.post("/api/jobs", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert len(data["job_ids"]) == 1

    def test_create_local_only_job_assigns_current_node(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
            "preset_id": 1,
            "local_only": True,
        }
        response = seeded_client.post("/api/jobs", json=payload)
        assert response.status_code == 200
        job_id = response.json()["job_ids"][0]

        get_resp = seeded_client.get(f"/api/jobs/{job_id}")
        assert get_resp.status_code == 200
        data = get_resp.json()
        assert data["assigned_worker_id"]
        assert data["remote_job_id"] is None

    def test_create_job_without_preset_or_settings(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
        }
        response = seeded_client.post("/api/jobs", json=payload)
        assert response.status_code == 422

    def test_create_job_with_preset_and_settings_override(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
            "preset_id": 1,
            "settings": {
                "crf": 30,
                "encoder_preset": 4,
                "svt_params": "tune=0",
                "audio_bitrate": "96k",
                "skip_crop_detect": False,
                "max_resolution": 1080,
            },
        }
        response = seeded_client.post("/api/jobs", json=payload)
        assert response.status_code == 200
        job_id = response.json()["job_ids"][0]

        get_resp = seeded_client.get(f"/api/jobs/{job_id}")
        assert get_resp.status_code == 200
        assert "modified" in get_resp.json()["preset_name_snapshot"]

    def test_create_job_forwards_to_leader_with_resolved_settings(
        self, seeded_client, monkeypatch
    ):
        from app.services.distributed import distributed_service

        captured = {}

        async def fake_request(method, path, *, params=None, json_body=None):
            captured["method"] = method
            captured["path"] = path
            captured["json_body"] = json_body
            return {"job_ids": [42]}

        monkeypatch.setattr(distributed_service, "should_use_leader", lambda: True)
        monkeypatch.setattr(distributed_service, "request_leader", fake_request)

        response = seeded_client.post(
            "/api/jobs",
            json={"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1},
        )

        assert response.status_code == 200
        assert response.json()["job_ids"] == [42]
        assert captured["method"] == "POST"
        assert captured["path"] == "/api/jobs"
        assert captured["json_body"]["settings"]["crf"] == 26
        assert captured["json_body"]["preset_name_snapshot"] == "Default"
        assert "preset_id" not in captured["json_body"]

    def test_create_job_keeps_forwarded_preset_name(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
            "settings": {"crf": 26},
            "preset_name_snapshot": "Default",
        }
        response = seeded_client.post("/api/jobs", json=payload)
        assert response.status_code == 200
        job_id = response.json()["job_ids"][0]

        get_resp = seeded_client.get(f"/api/jobs/{job_id}")
        assert get_resp.json()["preset_name_snapshot"] == "Default"
        assert get_resp.json()["preset_id"] is None


class TestGetJob:
    def test_get_job_returns_settings_as_dict(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
            "preset_id": 1,
        }
        create_resp = seeded_client.post("/api/jobs", json=payload)
        job_id = create_resp.json()["job_ids"][0]

        response = seeded_client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data["settings"], dict)
        assert "crf" in data["settings"]


class TestListJobs:
    def test_list_jobs_with_status_filter(self, seeded_client):
        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        seeded_client.post("/api/jobs", json=payload)

        response = seeded_client.get("/api/jobs?status=pending&limit=10&offset=0")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 1
        assert all(j["status"] == "pending" for j in data["jobs"])

    def test_list_jobs_forwards_to_leader(self, seeded_client, monkeypatch):
        from app.services.distributed import distributed_service

        captured = {}

        async def fake_request(method, path, *, params=None, json_body=None):
            captured["method"] = method
            captured["path"] = path
            captured["params"] = params
            return {"jobs": [], "total": 0}

        monkeypatch.setattr(distributed_service, "should_use_leader", lambda: True)
        monkeypatch.setattr(distributed_service, "request_leader", fake_request)

        response = seeded_client.get("/api/jobs?status=pending&limit=10&offset=0")

        assert response.status_code == 200
        assert response.json() == {"jobs": [], "total": 0}
        assert captured["method"] == "GET"
        assert captured["path"] == "/api/jobs"
        assert captured["params"]["cluster"] == "true"

    def test_leader_without_queue_rejects_changes(self, seeded_client, monkeypatch):
        from app.services.distributed import distributed_service

        monkeypatch.setattr(settings, "DISTRIBUTED_ENABLED", True)
        monkeypatch.setattr(distributed_service, "should_use_leader", lambda: False)
        monkeypatch.setattr(distributed_service, "_term", None)

        response = seeded_client.post(
            "/api/jobs",
            json={"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1},
        )

        assert response.status_code == 503

    def test_get_job_can_omit_log(self, seeded_client):
        job_id = seeded_client.post(
            "/api/jobs",
            json={"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1},
        ).json()["job_ids"][0]

        async def set_log():
            async with AsyncSessionLocal() as db:
                job = await db.get(Job, job_id)
                job.log = "encoder output"
                await db.commit()

        asyncio.run(set_log())

        response = seeded_client.get(f"/api/jobs/{job_id}?include_log=false")

        assert response.status_code == 200
        assert response.json()["log"] == ""


class TestBatchJobs:
    def test_create_batch_jobs(self, seeded_client):
        payload = {
            "files": [str(VIDEO_ROOT / "a.mkv"), str(VIDEO_ROOT / "b.mkv")],
            "preset_id": 1,
        }
        response = seeded_client.post("/api/jobs/batch", json=payload)
        assert response.status_code == 200
        assert len(response.json()["job_ids"]) == 2

    def test_create_batch_jobs_rejects_invalid_source(self, seeded_client):
        converted = VIDEO_ROOT / "a_conv.mkv"
        converted.write_bytes(b"converted output")
        try:
            response = seeded_client.post(
                "/api/jobs/batch",
                json={"files": [str(converted)], "preset_id": 1},
            )
        finally:
            converted.unlink(missing_ok=True)

        assert response.status_code == 422
        assert (
            "Converted outputs cannot be queued as sources" in response.json()["detail"]
        )

    def test_create_batch_jobs_forwards_one_atomic_request(
        self, seeded_client, monkeypatch
    ):
        """A follower must not leave half a batch behind on the leader."""
        from app.services.distributed import distributed_service

        calls = []

        async def fake_request(method, path, *, params=None, json_body=None):
            calls.append((method, path, json_body))
            return {"job_ids": [11, 12]}

        monkeypatch.setattr(distributed_service, "should_use_leader", lambda: True)
        monkeypatch.setattr(distributed_service, "request_leader", fake_request)

        files = [str(VIDEO_ROOT / "test.mkv"), str(VIDEO_ROOT / "a.mkv")]
        response = seeded_client.post(
            "/api/jobs/batch",
            json={"files": files, "preset_id": 1, "notes": "batch"},
        )

        assert response.status_code == 200
        assert response.json()["job_ids"] == [11, 12]
        assert len(calls) == 1
        method, path, body = calls[0]
        assert (method, path) == ("POST", "/api/jobs/batch")
        assert body["files"] == sorted(files)
        # Preset ids are node-local: the leader receives resolved settings.
        assert "preset_id" not in body
        assert body["settings"]["crf"] == 26
        assert body["preset_name_snapshot"] == "Default"
        assert body["notes"] == "batch"

    def test_batch_keeps_the_forwarded_preset_name(self, seeded_client):
        """The leader stores the follower's resolved settings and name."""
        response = seeded_client.post(
            "/api/jobs/batch",
            json={
                "files": [str(VIDEO_ROOT / "b.mkv")],
                "settings": {
                    "crf": 30,
                    "encoder_preset": 4,
                    "svt_params": "",
                    "audio_bitrate": "96k",
                    "skip_crop_detect": False,
                    "max_resolution": 1080,
                },
                "preset_name_snapshot": "Follower Preset",
            },
        )

        assert response.status_code == 200
        job = seeded_client.get(f"/api/jobs/{response.json()['job_ids'][0]}").json()
        assert job["preset_name_snapshot"] == "Follower Preset"
        assert job["preset_id"] is None

    def test_failed_batch_forward_creates_no_local_jobs(
        self, seeded_client, monkeypatch
    ):
        from app.services.distributed import LeaderRequestError, distributed_service

        async def failing_request(*_args, **_kwargs):
            raise LeaderRequestError(500, "leader failed")

        monkeypatch.setattr(distributed_service, "should_use_leader", lambda: True)
        monkeypatch.setattr(distributed_service, "request_leader", failing_request)

        response = seeded_client.post(
            "/api/jobs/batch",
            json={"files": [str(VIDEO_ROOT / "test.mkv")], "preset_id": 1},
        )

        assert response.status_code == 500
        assert seeded_client.get("/api/jobs?cluster=false").json()["total"] == 0


class TestHistoryDateFilters:
    @staticmethod
    def _seed(created_at, completed_at=None, status="completed"):
        async def seed():
            async with AsyncSessionLocal() as db:
                job = Job(
                    source_file=str(VIDEO_ROOT / "dated.mkv"),
                    output_file=str(VIDEO_ROOT / "dated_conv.mkv"),
                    settings="{}",
                    status=status,
                    created_at=created_at,
                    completed_at=completed_at,
                )
                db.add(job)
                await db.commit()
                await db.refresh(job)
                return job.id

        return asyncio.run(seed())

    def test_clear_older_than_keeps_newer_same_day_jobs(self, client):
        newer = self._seed(datetime(2026, 1, 2, 9), datetime(2026, 1, 2, 12))
        older = self._seed(datetime(2026, 1, 1, 9), datetime(2026, 1, 1, 12))

        response = client.delete(
            "/api/jobs/history?older_than=2026-01-02T00:00:00.000Z"
        )

        assert response.status_code == 200
        remaining = {job["id"] for job in client.get("/api/jobs").json()["jobs"]}
        assert newer in remaining
        assert older not in remaining

    def test_date_to_covers_the_selected_day(self, client):
        early = self._seed(datetime(2026, 1, 2, 0, 30))
        late = self._seed(datetime(2026, 1, 2, 23, 30))
        after = self._seed(datetime(2026, 1, 3, 0, 30))

        ids = {
            job["id"]
            for job in client.get("/api/jobs?date_to=2026-01-02").json()["jobs"]
        }

        assert {early, late} <= ids
        assert after not in ids

    def test_date_from_starts_at_midnight(self, client):
        inside = self._seed(datetime(2026, 1, 2, 0, 0))
        outside = self._seed(datetime(2026, 1, 1, 23, 59))

        ids = {
            job["id"]
            for job in client.get("/api/jobs?date_from=2026-01-02").json()["jobs"]
        }

        assert inside in ids
        assert outside not in ids

    @pytest.mark.parametrize("param", ["date_from", "date_to"])
    def test_invalid_date_filter_is_rejected(self, client, param):
        assert client.get(f"/api/jobs?{param}=yesterday").status_code == 422


class TestRetryJob:
    def test_retry_job(self, seeded_client):
        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        create_resp = seeded_client.post("/api/jobs", json=payload)
        job_id = create_resp.json()["job_ids"][0]

        async def complete_job():
            async with AsyncSessionLocal() as db:
                from datetime import datetime, timezone

                result = await db.execute(select(Job).where(Job.id == job_id))
                job = result.scalar_one()
                job.status = "completed"
                job.completed_at = datetime.now(timezone.utc)
                await db.commit()

        asyncio.run(complete_job())

        response = seeded_client.post(f"/api/jobs/{job_id}/retry")
        assert response.status_code == 200
        assert len(response.json()["job_ids"]) == 1


class TestSaveJobAsPreset:
    def test_save_job_as_preset(self, seeded_client):
        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        create_resp = seeded_client.post("/api/jobs", json=payload)
        job_id = create_resp.json()["job_ids"][0]

        response = seeded_client.post(f"/api/jobs/{job_id}/save-as-preset?name=FromJob")
        assert response.status_code == 200
        assert response.json()["name"] == "FromJob"

    @pytest.mark.parametrize("name", ["", "<script>alert(1)</script>"])
    def test_save_job_as_preset_validates_the_name(self, seeded_client, name):
        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        job_id = seeded_client.post("/api/jobs", json=payload).json()["job_ids"][0]

        response = seeded_client.post(f"/api/jobs/{job_id}/save-as-preset?name={name}")

        assert response.status_code == 422


class TestClearJobs:
    def test_clear_queued(self, seeded_client):
        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        seeded_client.post("/api/jobs", json=payload)

        response = seeded_client.delete("/api/jobs/queued")
        assert response.status_code == 200
        assert response.json()["deleted_count"] >= 1

    def test_clear_queued_cluster_false_stays_node_local(
        self, seeded_client, monkeypatch
    ):
        from app.services.distributed import distributed_service

        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        seeded_client.post("/api/jobs", json=payload)

        async def fail_request(*_args, **_kwargs):
            raise AssertionError("node-local clear should not forward")

        monkeypatch.setattr(distributed_service, "should_use_leader", lambda: True)
        monkeypatch.setattr(distributed_service, "request_leader", fail_request)

        response = seeded_client.delete("/api/jobs/queued?cluster=false")

        assert response.status_code == 200
        assert response.json()["deleted_count"] >= 1

    def test_clear_queued_includes_peer_queues(self, seeded_client, monkeypatch):
        from app.services.distributed import distributed_service

        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        seeded_client.post("/api/jobs", json=payload)

        async def fake_clear_peer_jobs(path):
            assert path == "/api/jobs/queued"
            return 2

        monkeypatch.setattr(settings, "DISTRIBUTED_ENABLED", True)
        monkeypatch.setattr(distributed_service, "should_use_leader", lambda: False)
        monkeypatch.setattr(distributed_service, "_term", 1)
        monkeypatch.setattr(
            distributed_service, "clear_peer_jobs", fake_clear_peer_jobs
        )

        response = seeded_client.delete("/api/jobs/queued")

        assert response.status_code == 200
        assert response.json()["deleted_count"] >= 3

    def test_clear_completed(self, seeded_client):
        response = seeded_client.delete("/api/jobs/completed")
        assert response.status_code == 200

    def test_delete_history_older_than(self, seeded_client):
        response = seeded_client.delete(
            "/api/jobs/history?older_than=2099-01-01T00:00:00Z"
        )
        assert response.status_code == 200


class TestCreateJobDestinationGuards:
    def test_output_already_on_disk_returns_409(self, seeded_client):
        source = VIDEO_ROOT / "output_taken.mkv"
        output = VIDEO_ROOT / "output_taken_conv.mkv"
        source.write_bytes(b"source")
        output.write_bytes(b"existing output")
        try:
            response = seeded_client.post(
                "/api/jobs",
                json={"source_file": str(source), "preset_id": 1},
            )
        finally:
            output.unlink(missing_ok=True)
            source.unlink(missing_ok=True)

        assert response.status_code == 409
        assert response.json()["detail"] == "Conversion output already exists"

    def test_cluster_identity_requires_local_only(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
            "preset_id": 1,
            "cluster_job_id": "node-a:5",
            "cluster_origin_node_id": "node-a",
            "cluster_origin_job_id": 5,
        }
        response = seeded_client.post("/api/jobs", json=payload)

        assert response.status_code == 422
        assert response.json()["detail"] == "Cluster identity requires local_only"

    def test_cluster_identity_conflict_returns_409(self, seeded_client):
        source = VIDEO_ROOT / "test.mkv"
        base_payload = {
            "source_file": str(source),
            "preset_id": 1,
            "local_only": True,
            "cluster_job_id": "node-a:77",
            "cluster_origin_node_id": "node-a",
            "cluster_origin_job_id": 77,
        }
        first = seeded_client.post("/api/jobs", json=base_payload)
        assert first.status_code == 200

        conflict = seeded_client.post(
            "/api/jobs",
            json={**base_payload, "source_file": str(VIDEO_ROOT / "a.mkv")},
        )

        assert conflict.status_code == 409
        assert conflict.json()["detail"] == (
            "Cluster identity belongs to a different conversion"
        )

    def test_cluster_identity_redispatch_replaces_failed_attempt(self, seeded_client):
        payload = {
            "source_file": str(VIDEO_ROOT / "test.mkv"),
            "preset_id": 1,
            "local_only": True,
            "cluster_job_id": "node-a:78",
            "cluster_origin_node_id": "node-a",
            "cluster_origin_job_id": 78,
        }
        first_id = seeded_client.post("/api/jobs", json=payload).json()["job_ids"][0]

        async def fail_job():
            async with AsyncSessionLocal() as db:
                job = await db.get(Job, first_id)
                job.status = "failed"
                job.error_message = "Interrupted by node shutdown"
                await db.commit()

        asyncio.run(fail_job())

        second = seeded_client.post("/api/jobs", json=payload)

        assert second.status_code == 200
        second_id = second.json()["job_ids"][0]
        job = seeded_client.get(f"/api/jobs/{second_id}?cluster=false").json()
        assert job["status"] == "pending"
        assert job["error_message"] is None


class TestNodeForwarding:
    @staticmethod
    def fake_node_client(handler):
        class FakeResponse:
            def __init__(self, payload, status_code=200):
                self._payload = payload
                self.status_code = status_code

            def raise_for_status(self):
                return None

            def json(self):
                return self._payload

        class FakeAsyncClient:
            def __init__(self, **_kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_exc):
                return False

            async def request(self, method, url, params=None, json=None):
                return await handler(method, url, params, json)

        return FakeAsyncClient

    def test_get_job_with_unknown_node_returns_503(self, seeded_client, monkeypatch):
        from app.services.distributed import distributed_service
        import app.routes.jobs as jobs_routes

        monkeypatch.setattr(distributed_service, "peers", lambda: [])
        monkeypatch.setattr(
            jobs_routes.httpx, "AsyncClient", self.fake_node_client(None)
        )

        response = seeded_client.get("/api/jobs/1", params={"node_id": "ghost"})

        assert response.status_code == 503
        assert response.json()["detail"] == "Worker is unavailable"

    def test_get_job_forwards_to_node_and_returns_payload(
        self, seeded_client, monkeypatch
    ):
        import app.routes.jobs as jobs_routes
        from app.services.distributed import PeerNode, distributed_service

        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        job_id = seeded_client.post("/api/jobs", json=payload).json()["job_ids"][0]
        job_json = seeded_client.get(f"/api/jobs/{job_id}").json()

        class FakeResponse200:
            def __init__(self, payload):
                self.status_code = 200
                self._payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self._payload

        captured = {}

        async def handler(method, url, params, json):
            captured["method"] = method
            captured["url"] = url
            captured["params"] = params
            return FakeResponse200(job_json)

        peer = PeerNode("node-b", "Worker", "http://node-b:8000", 0)
        monkeypatch.setattr(distributed_service, "peers", lambda: [peer])
        monkeypatch.setattr(
            jobs_routes.httpx, "AsyncClient", self.fake_node_client(handler)
        )

        response = seeded_client.get(
            f"/api/jobs/{job_id}", params={"node_id": "node-b"}
        )

        assert response.status_code == 200
        assert response.json()["id"] == job_id
        assert captured["method"] == "GET"
        assert captured["url"] == f"http://node-b:8000/api/jobs/{job_id}"
        assert captured["params"]["cluster"] == "false"
        assert captured["params"]["node_id"] == "node-b"

    def test_node_request_maps_http_status_error(self, seeded_client, monkeypatch):
        import app.routes.jobs as jobs_routes
        from app.services.distributed import PeerNode, distributed_service

        class FakeResponse404:
            status_code = 404

            def raise_for_status(self):
                request = httpx.Request("GET", "http://node-b:8000/api/jobs/1")
                response = httpx.Response(
                    404, request=httpx.Request("GET", "http://node-b:8000/api/jobs/1")
                )
                raise httpx.HTTPStatusError("404", request=request, response=response)

            def json(self):
                return {}

        async def handler(method, url, params, json):
            return FakeResponse404()

        peer = PeerNode("node-b", "Worker", "http://node-b:8000", 0)
        monkeypatch.setattr(distributed_service, "peers", lambda: [peer])
        monkeypatch.setattr(
            jobs_routes.httpx, "AsyncClient", self.fake_node_client(handler)
        )

        response = seeded_client.get("/api/jobs/1", params={"node_id": "node-b"})

        assert response.status_code == 404
        assert response.json()["detail"] == "Worker request failed"

    def test_node_request_maps_transport_error_to_502(self, seeded_client, monkeypatch):
        import app.routes.jobs as jobs_routes
        from app.services.distributed import PeerNode, distributed_service

        async def handler(method, url, params, json):
            raise httpx.ConnectError("connection refused")

        peer = PeerNode("node-b", "Worker", "http://node-b:8000", 0)
        monkeypatch.setattr(distributed_service, "peers", lambda: [peer])
        monkeypatch.setattr(
            jobs_routes.httpx, "AsyncClient", self.fake_node_client(handler)
        )

        response = seeded_client.get("/api/jobs/1", params={"node_id": "node-b"})

        assert response.status_code == 502
        assert response.json()["detail"] == "Worker is unavailable"

    def test_patch_position_forwards_to_node(self, seeded_client, monkeypatch):
        import app.routes.jobs as jobs_routes
        from app.services.distributed import PeerNode, distributed_service

        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        job_id = seeded_client.post("/api/jobs", json=payload).json()["job_ids"][0]

        captured = {}

        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {"success": True}

        async def handler(method, url, params, json):
            captured["method"] = method
            captured["json"] = json
            return FakeResponse()

        peer = PeerNode("node-b", "Worker", "http://node-b:8000", 0)
        monkeypatch.setattr(distributed_service, "peers", lambda: [peer])
        monkeypatch.setattr(
            jobs_routes.httpx, "AsyncClient", self.fake_node_client(handler)
        )

        response = seeded_client.patch(
            f"/api/jobs/{job_id}/position",
            json={"absolute": 1},
            params={"node_id": "node-b"},
        )

        assert response.status_code == 200
        assert captured["method"] == "PATCH"
        assert captured["json"] == {"absolute": 1}

    def test_patch_position_forwards_to_leader(self, seeded_client, monkeypatch):
        from app.services.distributed import distributed_service

        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        job_id = seeded_client.post("/api/jobs", json=payload).json()["job_ids"][0]

        captured = {}

        async def fake_request(method, path, *, params=None, json_body=None):
            captured["method"] = method
            captured["path"] = path
            captured["json_body"] = json_body
            return {"success": True}

        monkeypatch.setattr(distributed_service, "should_use_leader", lambda: True)
        monkeypatch.setattr(distributed_service, "request_leader", fake_request)

        response = seeded_client.patch(
            f"/api/jobs/{job_id}/position", json={"absolute": 1}
        )

        assert response.status_code == 200
        assert captured["method"] == "PATCH"
        assert captured["path"] == f"/api/jobs/{job_id}/position"
        assert captured["json_body"] == {"absolute": 1}

    def test_delete_job_with_unknown_node_returns_503(self, seeded_client, monkeypatch):
        import app.routes.jobs as jobs_routes
        from app.services.distributed import distributed_service

        monkeypatch.setattr(distributed_service, "peers", lambda: [])
        monkeypatch.setattr(
            jobs_routes.httpx, "AsyncClient", self.fake_node_client(None)
        )

        response = seeded_client.delete("/api/jobs/1", params={"node_id": "ghost"})

        assert response.status_code == 503


class TestCancelEdgeCases:
    def test_cancel_processing_job_without_remote_state_returns_409(
        self, seeded_client
    ):
        payload = {"source_file": str(VIDEO_ROOT / "test.mkv"), "preset_id": 1}
        job_id = seeded_client.post("/api/jobs", json=payload).json()["job_ids"][0]

        async def mark_processing():
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(Job).where(Job.id == job_id))
                job = result.scalar_one()
                job.status = "processing"
                await db.commit()

        asyncio.run(mark_processing())

        response = seeded_client.delete(f"/api/jobs/{job_id}")

        assert response.status_code == 409
        assert response.json()["detail"] == (
            "Worker state is unknown; cancellation cannot be confirmed"
        )


class TestRetryGuards:
    def test_retry_job_with_missing_source_returns_422(self, seeded_client):
        source = VIDEO_ROOT / "gone.mkv"
        source.write_bytes(b"source")
        payload = {"source_file": str(source), "preset_id": 1}
        job_id = seeded_client.post("/api/jobs", json=payload).json()["job_ids"][0]

        async def finish():
            async with AsyncSessionLocal() as db:
                from datetime import datetime, timezone

                result = await db.execute(select(Job).where(Job.id == job_id))
                job = result.scalar_one()
                job.status = "completed"
                job.completed_at = datetime.now(timezone.utc)
                await db.commit()

        asyncio.run(finish())
        source.unlink()

        response = seeded_client.post(f"/api/jobs/{job_id}/retry")

        assert response.status_code == 422


class TestClusterJobDedupe:
    def test_cluster_key_collapses_replicas_of_same_cluster_job(self):
        from app.routes.jobs import _cluster_job_key, _dedupe_cluster_jobs

        replica = {
            "cluster_job_id": "node-a:1",
            "source_file": "/videos/a.mkv",
            "output_file": "/videos/a_conv.mkv",
            "assigned_worker_id": "node-b",
            "status": "pending",
        }
        stale_replica = dict(replica, status="processing", assigned_worker_id="")
        original = {
            "cluster_job_id": None,
            "source_file": "/videos/a.mkv",
            "output_file": "/videos/a_conv.mkv",
            "assigned_worker_id": "node-a",
            "status": "pending",
        }

        assert _cluster_job_key(replica) == ("node-a:1", "", "", "")
        assert _cluster_job_key(original) == (
            "/videos/a.mkv",
            "/videos/a_conv.mkv",
            "node-a",
            "pending",
        )

        deduped = _dedupe_cluster_jobs([replica, stale_replica, original])
        assert len(deduped) == 2
