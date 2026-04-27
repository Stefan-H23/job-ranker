import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

os.environ["FLASK_ENV"] = "testing"

import server


@pytest.fixture(autouse=True)
def setup_dirs(tmp_path):
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    profile_dir = tmp_path / "profile"
    profile_dir.mkdir()

    with patch.object(server, "JOBS_DIR", jobs_dir), \
         patch.object(server, "PROFILE_DIR", profile_dir), \
         patch.object(server, "CONFIG_PATH", tmp_path / "config.json"):

        config = {"llm": {"provider": "bedrock", "model": "test-model", "region": "us-east-1", "max_concurrency": 2}}
        (tmp_path / "config.json").write_text(json.dumps(config))

        server.jobs_by_id = {}
        server.job_source_map = {}
        server.cv_text = ""
        server.aspirations_text = ""
        server.profile_ready = False
        server.config = config

        yield {"jobs_dir": jobs_dir, "profile_dir": profile_dir, "tmp_path": tmp_path}


@pytest.fixture
def client():
    server.app.config["TESTING"] = True
    with server.app.test_client() as c:
        yield c


def write_job_file(jobs_dir, filename, data):
    path = jobs_dir / filename
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


class TestGenerateJobId:
    def test_deterministic(self):
        id1 = server.generate_job_id("PM", "Acme", "https://x.com/1")
        id2 = server.generate_job_id("PM", "Acme", "https://x.com/1")
        assert id1 == id2

    def test_different_inputs(self):
        id1 = server.generate_job_id("PM", "Acme", "https://x.com/1")
        id2 = server.generate_job_id("Dev", "Acme", "https://x.com/2")
        assert id1 != id2

    def test_length(self):
        jid = server.generate_job_id("title", "company", "url")
        assert len(jid) == 16


class TestLoadJobs:
    def test_load_single_object(self, setup_dirs):
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1", "datetime": "2026-01-01T00:00:00Z"}
        write_job_file(setup_dirs["jobs_dir"], "job1.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        assert len(server.jobs_by_id) == 1

    def test_load_array(self, setup_dirs):
        jobs = [
            {"title": "PM", "company": "Acme", "url": "https://x.com/1"},
            {"title": "Dev", "company": "Acme", "url": "https://x.com/2"},
        ]
        write_job_file(setup_dirs["jobs_dir"], "jobs.json", jobs)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        assert len(server.jobs_by_id) == 2

    def test_duplicate_detection(self, setup_dirs):
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1"}
        write_job_file(setup_dirs["jobs_dir"], "a_job1.json", job)
        write_job_file(setup_dirs["jobs_dir"], "b_job2.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        assert len(server.jobs_by_id) == 1

    def test_stale_duplicate_flag_ignored(self, setup_dirs):
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1", "duplicate": True}
        write_job_file(setup_dirs["jobs_dir"], "job.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        assert len(server.jobs_by_id) == 1

    def test_invalid_file_skipped(self, setup_dirs):
        (setup_dirs["jobs_dir"] / "bad.json").write_text("not json", encoding="utf-8")
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1"}
        write_job_file(setup_dirs["jobs_dir"], "good.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        assert len(server.jobs_by_id) == 1


class TestSaveJobField:
    def test_save_rating(self, setup_dirs):
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1", "rating": None}
        write_job_file(setup_dirs["jobs_dir"], "job.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        job_id = list(server.jobs_by_id.keys())[0]
        result = server.save_job_field(job_id, "rating", "applied")
        assert result is True
        assert server.jobs_by_id[job_id]["rating"] == "applied"

        saved = json.loads((setup_dirs["jobs_dir"] / "job.json").read_text())
        assert saved["rating"] == "applied"

    def test_save_to_array_file(self, setup_dirs):
        jobs = [
            {"title": "PM", "company": "Acme", "url": "https://x.com/1", "rating": None},
            {"title": "Dev", "company": "Acme", "url": "https://x.com/2", "rating": None},
        ]
        write_job_file(setup_dirs["jobs_dir"], "jobs.json", jobs)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        job_ids = list(server.jobs_by_id.keys())
        server.save_job_field(job_ids[1], "rating", "dismissed")

        saved = json.loads((setup_dirs["jobs_dir"] / "jobs.json").read_text())
        assert saved[1]["rating"] == "dismissed"
        assert saved[0]["rating"] is None


class TestParseLlmResponse:
    def test_valid_json(self):
        text = '{"fit": 85, "interest": 72, "fit_reason": "good match", "interest_reason": "aligned"}'
        fit, interest, extracted = server.parse_llm_response(text)
        assert fit == 85
        assert interest == 72
        assert extracted == {}

    def test_code_fenced_json(self):
        text = '```json\n{"fit": 50, "interest": 60, "fit_reason": "ok", "interest_reason": "ok"}\n```'
        fit, interest, extracted = server.parse_llm_response(text)
        assert fit == 50
        assert interest == 60

    def test_clamps_values(self):
        text = '{"fit": 150, "interest": -10, "fit_reason": "x", "interest_reason": "y"}'
        fit, interest, extracted = server.parse_llm_response(text)
        assert fit == 100
        assert interest == 0

    def test_extracts_location_and_salary(self):
        text = '{"fit": 70, "interest": 60, "fit_reason": "ok", "interest_reason": "ok", "city": "Newcastle Upon Tyne", "country": "United Kingdom", "location_type": "hybrid", "salary_range": "£70K/yr - £80K/yr"}'
        fit, interest, extracted = server.parse_llm_response(text)
        assert extracted["city"] == "Newcastle Upon Tyne"
        assert extracted["country"] == "United Kingdom"
        assert extracted["location_type"] == "hybrid"
        assert extracted["salary_range"] == "£70K/yr - £80K/yr"


class TestApiEndpoints:
    def test_get_jobs(self, setup_dirs, client):
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1", "datetime": "2026-01-01T00:00:00Z"}
        write_job_file(setup_dirs["jobs_dir"], "job.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        resp = client.get("/api/jobs")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data) == 1
        assert data[0]["title"] == "PM"
        assert "id" in data[0]

    def test_get_profile_not_ready(self, client):
        resp = client.get("/api/profile")
        data = resp.get_json()
        assert data["profile_ready"] is False

    def test_set_rating_valid(self, setup_dirs, client):
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1", "rating": None}
        write_job_file(setup_dirs["jobs_dir"], "job.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        job_id = list(server.jobs_by_id.keys())[0]
        resp = client.put(f"/api/jobs/{job_id}/rating", json={"rating": "maybe"})
        assert resp.status_code == 200
        assert resp.get_json()["rating"] == "maybe"

    def test_set_rating_invalid(self, setup_dirs, client):
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1", "rating": None}
        write_job_file(setup_dirs["jobs_dir"], "job.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        job_id = list(server.jobs_by_id.keys())[0]
        resp = client.put(f"/api/jobs/{job_id}/rating", json={"rating": "invalid"})
        assert resp.status_code == 400

    def test_set_rating_not_found(self, client):
        resp = client.put("/api/jobs/nonexistent/rating", json={"rating": "applied"})
        assert resp.status_code == 404

    def test_set_rating_null(self, setup_dirs, client):
        job = {"title": "PM", "company": "Acme", "url": "https://x.com/1", "rating": "applied"}
        write_job_file(setup_dirs["jobs_dir"], "job.json", job)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()

        job_id = list(server.jobs_by_id.keys())[0]
        resp = client.put(f"/api/jobs/{job_id}/rating", json={"rating": None})
        assert resp.status_code == 200
        assert resp.get_json()["rating"] is None

    def test_analyse_no_profile(self, client):
        resp = client.post("/api/analyse", json={"mode": "new"})
        assert resp.status_code == 400

    def test_analyse_invalid_mode(self, setup_dirs, client):
        server.profile_ready = True
        resp = client.post("/api/analyse", json={"mode": "invalid"})
        assert resp.status_code == 400

    def test_analysis_status(self, client):
        resp = client.get("/api/analyse/status")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "running" in data
        assert "total" in data
        assert "done" in data

    def test_get_config(self, client):
        resp = client.get("/api/config")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "provider" in data
        assert "model" in data


    def test_reload_picks_up_new_file(self, setup_dirs, client):
        job1 = {"title": "PM", "company": "Acme", "url": "https://x.com/1"}
        write_job_file(setup_dirs["jobs_dir"], "job1.json", job1)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            server.load_jobs()
        assert len(server.jobs_by_id) == 1

        job2 = {"title": "Dev", "company": "Beta", "url": "https://x.com/2"}
        write_job_file(setup_dirs["jobs_dir"], "job2.json", job2)

        with patch.object(server, "JOBS_DIR", setup_dirs["jobs_dir"]):
            resp = client.get("/api/reload")
        assert resp.status_code == 200
        assert resp.get_json()["jobs_loaded"] == 2

        resp = client.get("/api/jobs")
        titles = {j["title"] for j in resp.get_json()}
        assert titles == {"PM", "Dev"}


class TestJobToDict:
    def test_includes_id(self):
        entry = {"title": "PM", "company": "Acme", "url": "https://x.com/1"}
        result = server.job_to_dict("abc123", entry)
        assert result["id"] == "abc123"
        assert result["title"] == "PM"

    def test_null_scores(self):
        entry = {"title": "PM", "company": "Acme", "url": "https://x.com/1", "fit": None, "interest": None}
        result = server.job_to_dict("abc123", entry)
        assert result["fit"] is None
        assert result["interest"] is None
