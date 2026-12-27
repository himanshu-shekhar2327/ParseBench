"""Running ParseBench as a shared website (for example a Hugging Face Space):
the built app served at the same address as the API, an optional password,
and a public-demo mode that forgets old documents."""

import base64
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend import history, parser_runs
from backend.main import app
from tests.helpers import pdf_bytes

DEMO_OFF = {"PARSEBENCH_PUBLIC_DEMO": "", "PARSEBENCH_KEEP_HOURS": "", "PARSEBENCH_PASSWORD": ""}


def basic(password: str, user: str = "visitor") -> dict:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def fake_parser(path):
    return {"markdown": "# Hi", "boxes": [], "table_count": 0,
            "boxes_note": None, "cold_start": False, "partial_note": None}


def parse(client: TestClient, width: int) -> str:
    """Parse a PDF unique to `width` with a fake parser; returns its document id."""
    with mock.patch.dict(parser_runs.PARSER_FUNCTIONS, {"liteparse": fake_parser}):
        r = client.post("/api/parse/liteparse",
                        files={"file": (f"doc{width}.pdf", pdf_bytes([(width, 800)]), "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()["document_id"]


def age(document_id: str, hours: float) -> None:
    """Pretend the document was last run `hours` ago."""
    stamp = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    with sqlite3.connect(history.data_dir() / "parsebench.db") as db:
        db.execute("UPDATE documents SET last_run_at = ? WHERE id = ?", (stamp, document_id))


class FrontendServingTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.dir = Path(tempfile.mkdtemp(prefix="parsebench-dist-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / "index.html").write_text("<html>ParseBench app</html>", encoding="utf-8")
        (self.dir / "assets").mkdir()
        (self.dir / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"PARSEBENCH_FRONTEND_DIR": str(self.dir)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_root_serves_the_built_app(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("ParseBench app", r.text)
        self.assertTrue(r.headers["content-type"].startswith("text/html"))

    def test_built_assets_are_served(self):
        r = self.client.get("/assets/app.js")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.text, "console.log(1)")

    def test_api_routes_still_answer(self):
        self.assertEqual(self.client.get("/api/health").json()["status"], "ok")

    def test_an_unknown_api_path_is_a_json_404_not_the_app(self):
        r = self.client.get("/api/nothing-here")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json(), {"detail": "Not Found"})

    def test_a_missing_file_is_a_404(self):
        self.assertEqual(self.client.get("/assets/missing.js").status_code, 404)

    def test_a_path_no_file_can_have_is_a_404_not_a_server_error(self):
        self.assertEqual(self.client.get("/assets/app%00.js").status_code, 404)

    def test_files_outside_the_app_folder_are_never_served(self):
        secret = self.dir.parent / f"{self.dir.name}-secret.txt"
        secret.write_text("top secret", encoding="utf-8")
        self.addCleanup(secret.unlink)
        for path in (f"/..%2F{secret.name}", f"/%2E%2E/{secret.name}", f"/assets/..%2F..%2F{secret.name}"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 404, path)
            self.assertNotIn("top secret", r.text)

    def test_without_a_built_app_the_root_describes_the_api(self):
        with mock.patch.dict(os.environ, {"PARSEBENCH_FRONTEND_DIR": ""}):
            r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["docs"], "/docs")


class PasswordTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        patcher = mock.patch.dict(os.environ, {**DEMO_OFF, "PARSEBENCH_PASSWORD": "open sesame"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_request_without_the_password_is_refused(self):
        r = self.client.get("/api/runs")
        self.assertEqual(r.status_code, 401)
        self.assertIn("Basic", r.headers["www-authenticate"])

    def test_the_right_password_lets_requests_through(self):
        self.assertEqual(self.client.get("/api/runs", headers=basic("open sesame")).status_code, 200)

    def test_a_wrong_or_broken_password_is_refused(self):
        self.assertEqual(self.client.get("/api/runs", headers=basic("guess")).status_code, 401)
        self.assertEqual(self.client.get("/api/runs", headers={"Authorization": "Basic !!!"}).status_code, 401)
        self.assertEqual(self.client.get("/api/runs", headers={"Authorization": "Bearer x"}).status_code, 401)

    def test_the_app_page_needs_the_password_too(self):
        self.assertEqual(self.client.get("/").status_code, 401)

    def test_the_health_check_needs_no_password(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)

    def test_no_password_set_means_no_login(self):
        with mock.patch.dict(os.environ, {"PARSEBENCH_PASSWORD": ""}):
            self.assertEqual(self.client.get("/api/runs").status_code, 200)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_by_default_it_is_not_a_public_demo(self):
        with mock.patch.dict(os.environ, DEMO_OFF):
            self.assertEqual(self.client.get("/api/config").json(), {"public_demo": False, "keep_hours": None})

    def test_a_public_demo_says_how_long_documents_are_kept(self):
        with mock.patch.dict(os.environ, {**DEMO_OFF, "PARSEBENCH_PUBLIC_DEMO": "1", "PARSEBENCH_KEEP_HOURS": "6"}):
            self.assertEqual(self.client.get("/api/config").json(), {"public_demo": True, "keep_hours": 6})

    def test_a_public_demo_keeps_documents_24_hours_unless_told_otherwise(self):
        for hours in ("", "soon", "0", "-3"):
            with mock.patch.dict(os.environ, {**DEMO_OFF, "PARSEBENCH_PUBLIC_DEMO": "true", "PARSEBENCH_KEEP_HOURS": hours}):
                self.assertEqual(self.client.get("/api/config").json()["keep_hours"], 24, hours)


class ForgetOldDocumentsTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_only_documents_older_than_the_limit_are_deleted(self):
        with mock.patch.dict(os.environ, DEMO_OFF):
            old, new = parse(self.client, 701), parse(self.client, 702)
        stored = history.document_path(old)
        age(old, 30)
        age(new, 1)
        self.assertEqual(history.delete_documents_older_than(24), 1)
        self.assertIsNone(history.get_document(old))
        self.assertFalse(stored.exists())
        self.assertIsNotNone(history.get_document(new))

    def test_a_public_demo_forgets_old_documents_when_someone_parses(self):
        with mock.patch.dict(os.environ, {**DEMO_OFF, "PARSEBENCH_PUBLIC_DEMO": "1"}):
            old = parse(self.client, 711)
            age(old, 25)
            parse(self.client, 712)
        self.assertIsNone(history.get_document(old))

    def test_a_public_demo_forgets_old_documents_when_someone_lists_them(self):
        with mock.patch.dict(os.environ, {**DEMO_OFF, "PARSEBENCH_PUBLIC_DEMO": "1"}):
            old = parse(self.client, 721)
            age(old, 25)
            names = [d["filename"] for d in self.client.get("/api/documents").json()["documents"]]
            runs = self.client.get("/api/runs", params={"document": old}).json()
        self.assertNotIn("doc721.pdf", names)
        self.assertEqual(runs["total"], 0)

    def test_outside_a_public_demo_old_documents_stay(self):
        with mock.patch.dict(os.environ, DEMO_OFF):
            old = parse(self.client, 731)
            age(old, 500)
            parse(self.client, 732)
            self.client.get("/api/documents")
        self.assertIsNotNone(history.get_document(old))


ROOT = Path(__file__).resolve().parent.parent


DOCKERFILES = ("Dockerfile", "Dockerfile.liteparse")


class ContainerStartTests(unittest.TestCase):
    """Both images listen where their host says: Cloud Run sets PORT (8080),
    Render sets 10000, a Hugging Face Space expects 7860 and sets nothing."""

    def started_with(self, dockerfile: str, **env) -> list:
        """Run the image's CMD with a stand-in uvicorn that prints its arguments."""
        line = next(l for l in (ROOT / dockerfile).read_text(encoding="utf-8").splitlines()
                    if l.startswith("CMD "))
        command = json.loads(line[len("CMD "):])
        bin_dir = Path(tempfile.mkdtemp(prefix="parsebench-bin-"))
        self.addCleanup(shutil.rmtree, bin_dir, ignore_errors=True)
        fake = bin_dir / "uvicorn"
        fake.write_text('#!/bin/sh\necho "$@"\n', encoding="utf-8")
        fake.chmod(0o755)
        base = {k: v for k, v in os.environ.items() if k != "PORT"}
        result = subprocess.run(command, env={**base, "PATH": f"{bin_dir}:{base['PATH']}", **env},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.split()

    def test_it_listens_on_the_port_the_host_gives(self):
        for dockerfile in DOCKERFILES:
            args = self.started_with(dockerfile, PORT="10000")
            self.assertEqual(args[args.index("--port") + 1], "10000", dockerfile)

    def test_without_a_port_it_listens_on_7860(self):
        for dockerfile in DOCKERFILES:
            args = self.started_with(dockerfile)
            self.assertEqual(args[args.index("--port") + 1], "7860", dockerfile)
            self.assertIn("backend.main:app", args)


def packages(requirements: str) -> set:
    """Package names in a requirements file, without extras, comments or -r lines."""
    names = set()
    for line in (ROOT / requirements).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            names.add(re.split(r"[\[<>=!~; ]", line, maxsplit=1)[0].lower())
    return names


class LiteParseImageTests(unittest.TestCase):
    """The LiteParse-only image for small free hosts (Render: 512 MB of memory)."""

    def test_it_needs_everything_the_full_app_does_except_docling(self):
        self.assertEqual(packages("requirements-lite.txt"), packages("requirements.txt") - {"docling"})

    def test_it_installs_neither_docling_nor_pytorch(self):
        text = (ROOT / "Dockerfile.liteparse").read_text(encoding="utf-8")
        self.assertIn("requirements-lite.txt", text)
        self.assertNotRegex(text, r"requirements\.txt|torch|docling")

    def test_it_stops_the_liteparse_worker_after_each_run(self):
        text = (ROOT / "Dockerfile.liteparse").read_text(encoding="utf-8")
        self.assertRegex(text, r"PARSEBENCH_LOW_MEMORY=1\b")
        self.assertNotIn("PARSEBENCH_LOW_MEMORY", (ROOT / "Dockerfile").read_text(encoding="utf-8"))

    def test_its_build_checks_liteparse_alone(self):
        text = (ROOT / "Dockerfile.liteparse").read_text(encoding="utf-8")
        self.assertIn("RUN python scripts/warm_up_parsers.py liteparse", text)

    def test_render_builds_it_on_the_free_plan(self):
        import yaml

        blueprint = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))
        (service,) = blueprint["services"]
        self.assertEqual(service["type"], "web")
        self.assertEqual(service["runtime"], "docker")
        self.assertEqual(service["plan"], "free")
        self.assertEqual(service["healthCheckPath"], "/api/health")
        self.assertTrue((ROOT / service["dockerfilePath"]).samefile(ROOT / "Dockerfile.liteparse"))


class WarmUpTests(unittest.TestCase):
    """scripts/warm_up_parsers.py: run the named local parsers once, fail on any error."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        self.addCleanup(sys.path.remove, str(ROOT / "scripts"))
        import warm_up_parsers

        self.warm = warm_up_parsers
        self.calls = []

        def fake_run(parser_id, path):
            self.calls.append((parser_id, Path(path).suffix))
            return {"markdown": "Invoice 1042"}, 0.1

        for name, value in (("run_parser", fake_run), ("close_parsers", lambda: None)):
            patcher = mock.patch.object(warm_up_parsers, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        quiet = mock.patch("sys.stdout", new_callable=io.StringIO)
        self.output = quiet.start()
        self.addCleanup(quiet.stop)

    def test_with_no_names_it_warms_up_every_local_parser(self):
        self.assertEqual(self.warm.main([]), 0)
        self.assertEqual(self.calls, [("liteparse", ".pdf"), ("liteparse", ".png"),
                                      ("docling", ".pdf"), ("docling", ".png")])

    def test_it_warms_up_only_the_parsers_named(self):
        self.assertEqual(self.warm.main(["liteparse"]), 0)
        self.assertEqual({parser for parser, _ in self.calls}, {"liteparse"})

    def test_an_unknown_parser_name_fails_before_running_anything(self):
        self.assertEqual(self.warm.main(["azure"]), 2)
        self.assertEqual(self.calls, [])
        self.assertIn("Unknown local parser: azure", self.output.getvalue())


class CloudRunScriptTests(unittest.TestCase):
    """scripts/deploy_cloudrun.sh --dry-run: what would be sent and run, without gcloud."""

    def dry_run(self, **env) -> str:
        base = {k: v for k, v in os.environ.items() if k != "PARSEBENCH_PASSWORD"}
        result = subprocess.run(
            ["bash", str(ROOT / "scripts" / "deploy_cloudrun.sh"), "--dry-run"],
            cwd=ROOT, env={**base, "PROJECT": "demo-project", "GCLOUD": "gcloud-is-not-called", **env},
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def deploy_command(self, out: str) -> str:
        return next(l for l in out.splitlines() if " run deploy " in l)

    def test_it_runs_one_instance_at_most_none_while_idle_and_bills_only_requests(self):
        deploy = self.deploy_command(self.dry_run())
        for flag in ("--max-instances 1", "--min-instances 0", "--cpu-throttling",
                     "--allow-unauthenticated", "--region us-central1"):
            self.assertIn(flag, deploy)

    def test_it_gives_docling_the_memory_and_time_it_needs(self):
        deploy = self.deploy_command(self.dry_run())
        for flag in ("--memory 4Gi", "--cpu 2", "--timeout 900"):
            self.assertIn(flag, deploy)

    def test_the_image_is_built_from_the_committed_code_and_tagged_with_its_commit(self):
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True, check=True).stdout.strip()
        out = self.dry_run()
        image = f"us-central1-docker.pkg.dev/demo-project/parsebench/parsebench:{commit}"
        build = next(l for l in out.splitlines() if " builds submit " in l)
        self.assertIn(f"--tag {image}", build)
        self.assertIn(f"--image {image}", self.deploy_command(out))

    def test_only_committed_files_are_sent(self):
        files = [l for l in self.dry_run().splitlines() if l.startswith("./")]
        self.assertIn("./Dockerfile", files)
        self.assertIn("./backend/main.py", files)
        for private in ("./.env", "./backend.md"):
            self.assertNotIn(private, files)
        self.assertFalse([f for f in files if f.startswith(("./data/", "./.venv/", "./node_modules/"))])

    def test_a_password_goes_in_a_file_never_on_the_command_line(self):
        out = self.dry_run(PARSEBENCH_PASSWORD="s3cret pass'word")
        self.assertIn("--env-vars-file", self.deploy_command(out))
        self.assertNotIn("s3cret", out)

    def test_without_a_password_no_old_password_is_left_set(self):
        deploy = self.deploy_command(self.dry_run())
        self.assertIn("--clear-env-vars", deploy)
        self.assertNotIn("--env-vars-file", deploy)


if __name__ == "__main__":
    unittest.main()
