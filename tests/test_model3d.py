"""3D media type: GLB contract, procedural runtime, and API/gallery flow."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient
from PIL import Image

from apps.api.main import create_app
from bootstrap import create_application_services
from core.model3d import GlbError, TriangleMesh, inspect_glb, write_glb
from core.quality import evaluate_model3d_output
from core.schemas import GenerationRequest
from core.schemas.model3d import Model3DMetadata
from generators.model3d.procedural import (
    SHAPES,
    build_mesh,
    choose_material,
    choose_shape,
    render_preview,
)


def _triangle(z: float = 0.0) -> TriangleMesh:
    return TriangleMesh(
        positions=[(0.0, 0.0, z), (1.0, 0.0, z), (0.0, 1.0, z)],
        normals=[(0.0, 0.0, 1.0)] * 3,
        indices=[0, 1, 2],
    )


def _rewrite_positions(path: Path, positions: list[tuple[float, float, float]]) -> None:
    data = bytearray(path.read_bytes())
    json_length = struct.unpack_from("<I", data, 12)[0]
    bin_start = 12 + 8 + json_length + 8
    for index, point in enumerate(positions):
        struct.pack_into("<3f", data, bin_start + index * 12, *point)
    path.write_bytes(bytes(data))


class GlbContractTests(TestCase):
    def test_written_glb_round_trips_through_the_inspector(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            mesh = build_mesh(
                "box",
                segments=12,
                size=2.0,
                base_color=(0.2, 0.4, 0.8, 1.0),
                metallic=0.0,
                roughness=0.5,
            )
            path = write_glb(mesh, Path(tmp_dir) / "box.glb", generator="test")
            metadata = inspect_glb(path)

        self.assertIsInstance(metadata, Model3DMetadata)
        self.assertEqual(metadata.format, "glb")
        self.assertEqual(metadata.triangle_count, 12)
        self.assertEqual(metadata.vertex_count, 36)
        self.assertEqual(metadata.mesh_count, 1)
        self.assertEqual(metadata.material_count, 1)
        self.assertEqual(metadata.texture_count, 0)
        self.assertEqual(metadata.dimensions, (2.0, 2.0, 2.0))
        self.assertTrue(metadata.validation.valid)
        self.assertEqual(metadata.validation.errors, [])

    def test_glb_header_and_chunks_follow_the_spec(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            path = write_glb(_triangle(), Path(tmp_dir) / "t.glb", generator="test")
            data = path.read_bytes()
        magic, version, length = struct.unpack_from("<III", data, 0)
        self.assertEqual(magic, 0x46546C67)
        self.assertEqual(version, 2)
        self.assertEqual(length, len(data))
        json_length, json_type = struct.unpack_from("<II", data, 12)
        self.assertEqual(json_type, 0x4E4F534A)
        self.assertEqual(json_length % 4, 0)
        document = json.loads(data[20 : 20 + json_length])
        self.assertEqual(document["asset"]["version"], "2.0")
        self.assertEqual(document["accessors"][0]["min"], [0.0, 0.0, 0.0])
        self.assertEqual(document["accessors"][0]["max"], [1.0, 1.0, 0.0])

    def test_every_procedural_shape_is_valid_and_faces_outward(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            for shape in SHAPES:
                with self.subTest(shape=shape):
                    mesh = build_mesh(
                        shape,
                        segments=16,
                        size=1.0,
                        base_color=(1.0, 1.0, 1.0, 1.0),
                        metallic=0.0,
                        roughness=0.5,
                    )
                    metadata = inspect_glb(
                        write_glb(mesh, Path(tmp_dir) / f"{shape}.glb", generator="t")
                    )
                    self.assertTrue(metadata.validation.valid, metadata.validation)
                    self.assertEqual(metadata.validation.warnings, [])
                    # Signed volume > 0 means the winding is counter-clockwise
                    # seen from outside, as glTF requires.
                    volume = 0.0
                    for start in range(0, len(mesh.indices), 3):
                        a, b, c = (mesh.positions[i] for i in mesh.indices[start : start + 3])
                        volume += (
                            a[0] * (b[1] * c[2] - b[2] * c[1])
                            - a[1] * (b[0] * c[2] - b[2] * c[0])
                            + a[2] * (b[0] * c[1] - b[1] * c[0])
                        ) / 6
                    self.assertGreater(volume, 0)

    def test_non_finite_positions_are_reported_as_errors(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            path = write_glb(_triangle(), Path(tmp_dir) / "nan.glb", generator="test")
            _rewrite_positions(path, [(float("nan"), 0.0, 0.0)])
            metadata = inspect_glb(path)
            report, _ = evaluate_model3d_output(path)
        self.assertFalse(metadata.validation.valid)
        self.assertIn("vertex positions contain NaN or infinite values", metadata.validation.errors)
        self.assertLessEqual(float(report["quality_score"]), 20.0)

    def test_degenerate_triangles_are_warnings(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            path = write_glb(_triangle(), Path(tmp_dir) / "flat.glb", generator="test")
            _rewrite_positions(path, [(0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)])
            metadata = inspect_glb(path)
        self.assertTrue(metadata.validation.valid)
        self.assertIn("1 degenerate (zero-area) triangles", metadata.validation.warnings)

    def test_non_glb_files_are_rejected(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "not.glb"
            path.write_bytes(b"PK\x03\x04" + b"\x00" * 64)
            with self.assertRaises(GlbError):
                inspect_glb(path)

    def test_writer_rejects_an_empty_mesh(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            with self.assertRaises(ValueError):
                write_glb(
                    TriangleMesh(positions=[], normals=[], indices=[]),
                    Path(tmp_dir) / "e.glb",
                    generator="t",
                )


class ProceduralRuntimeTests(TestCase):
    def test_shape_comes_from_request_then_keyword_then_seed(self) -> None:
        self.assertEqual(choose_shape("a red ball", 1, "torus"), "torus")
        self.assertEqual(choose_shape("a red ball", 1), "sphere")
        self.assertEqual(choose_shape("木製の箱", 1), "box")
        self.assertEqual(choose_material("金属の塔", 1)[0][:3], choose_material("silver", 1)[0][:3])
        self.assertEqual(choose_shape("abstract thing", 7), choose_shape("abstract thing", 7))
        with self.assertRaises(ValueError):
            choose_shape("x", 1, "teapot")

    def test_preview_draws_the_object_over_the_background(self) -> None:
        mesh = build_mesh(
            "sphere",
            segments=12,
            size=1.0,
            base_color=(0.9, 0.1, 0.1, 1.0),
            metallic=0.0,
            roughness=0.5,
        )
        image = render_preview(mesh, size=128)
        self.assertEqual(image.size, (128, 128))
        red, green, _blue = image.getpixel((64, 64))
        self.assertGreater(red, green + 40)


class Model3DApiTests(TestCase):
    def test_3d_job_runs_end_to_end_and_appears_in_gallery_with_metadata(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            services = create_application_services(
                db_path=root / "jobs.db",
                output_dir=root / "outputs" / "images",
            )
            client = TestClient(create_app(services, start_job_runner=False))

            models = client.get("/models?media_type=3d").json()["models"]
            self.assertEqual([m["id"] for m in models], ["procedural-mesh"])
            self.assertTrue(models[0]["is_available"])

            project_id = client.post("/projects", json={"name": "3D"}).json()["id"]
            create_response = client.post(
                "/generate/3d",
                json={
                    "prompt": "金色のドーナツ",
                    "model_id": "procedural-mesh",
                    "seed": 3,
                    "project_id": project_id,
                    "params": {"detail": "low"},
                },
            )
            self.assertEqual(create_response.status_code, 201, create_response.text)
            job_id = create_response.json()["job_id"]

            job = services.job_runner.run_once()
            assert job is not None and job.result is not None
            self.assertEqual(job.id, job_id)
            self.assertEqual(job.status, "succeeded", job.error_message)
            glb_path = Path(job.result.outputs[0])
            self.assertEqual(glb_path.suffix, ".glb")
            self.assertEqual(glb_path.parent.name, "models3d")
            self.assertTrue(Path(job.result.previews[0]).exists())
            metadata = job.result.metadata
            self.assertEqual(metadata["provenance"]["shape"], "torus")
            self.assertEqual(metadata["model3d"]["format"], "glb")
            self.assertTrue(metadata["model3d"]["validation"]["valid"])
            self.assertEqual(metadata["quality_report"]["method"], "heuristic_local_v1")

            gallery = client.get("/gallery?media_type=3d").json()
            self.assertEqual(len(gallery), 1)
            self.assertEqual(gallery[0]["job_id"], job_id)
            self.assertTrue(gallery[0]["preview_path"].endswith("_preview.png"))

            detail = client.get(f"/gallery/{gallery[0]['asset_id']}").json()
            self.assertEqual(detail["media_type"], "3d")
            self.assertTrue(detail["output_path"].endswith(".glb"))

            rerun = client.post(
                f"/gallery/{gallery[0]['asset_id']}/reuse", json={"action": "rerun"}
            )
            self.assertEqual(rerun.status_code, 201, rerun.text)
            rerun_job = services.job_runner.run_once()
            assert rerun_job is not None
            self.assertEqual(rerun_job.status, "succeeded", rerun_job.error_message)
            self.assertEqual(rerun_job.media_type, "3d")

            project_jobs = client.get(f"/projects/{project_id}/jobs").json()
            self.assertEqual(project_jobs["media_breakdown"], {"3d": 2})

            output_url = "/outputs/models3d/" + glb_path.name
            served = client.get(output_url)
            self.assertEqual(served.status_code, 200)
            self.assertEqual(served.headers["content-type"], "model/gltf-binary")

    def test_invalid_3d_params_are_rejected_before_queueing(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            services = create_application_services(
                db_path=root / "jobs.db",
                output_dir=root / "outputs" / "images",
            )
            client = TestClient(create_app(services, start_job_runner=False))
            for body in (
                {"prompt": "x", "params": {"shape": "teapot"}},
                {"prompt": "x", "params": {"detail": "ultra"}},
                {"prompt": "x", "params": {"size_m": 0}},
                {"prompt": "x", "params": {"preview_size": 20000}},
                {"prompt": "x", "params": {"preview_size": 0}},
                {"prompt": "x", "params": {"preview_size": -5}},
                {"prompt": "x", "params": {"preview_size": 63}},
                {"prompt": "x", "params": {"preview_size": 2049}},
                {"prompt": "x", "params": {"preview_size": 256.5}},
                {"prompt": "x", "params": {"preview_size": "abc"}},
                {"prompt": "x", "params": {"preview_size": True}},
                {"prompt": "x", "params": {"preview_size": None}},
                {"prompt": "x", "output_format": "obj"},
            ):
                with self.subTest(body=body):
                    response = client.post("/generate/3d", json=body)
                    self.assertEqual(response.status_code, 422, response.text)
            self.assertIsNone(services.job_runner.run_once())

    def test_valid_preview_size_sets_the_preview_dimensions(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            services = create_application_services(
                db_path=root / "jobs.db",
                output_dir=root / "outputs" / "images",
            )
            client = TestClient(create_app(services, start_job_runner=False))
            response = client.post(
                "/generate/3d",
                json={"prompt": "box", "params": {"detail": "low", "preview_size": 256}},
            )
            self.assertEqual(response.status_code, 201, response.text)
            job = services.job_runner.run_once()
            assert job is not None and job.result is not None
            self.assertEqual(job.status, "succeeded", job.error_message)
            with Image.open(job.result.previews[0]) as preview:
                self.assertEqual(preview.format, "PNG")
                self.assertEqual(preview.size, (256, 256))

    def test_generator_rejects_other_media_types(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            services = create_application_services(
                db_path=Path(tmp_dir) / "jobs.db",
                output_dir=Path(tmp_dir) / "outputs" / "images",
            )
            generator = services.generator_registry.get("3d")
            with self.assertRaises(ValueError):
                generator.validate_request(
                    GenerationRequest(media_type="video", prompt="x", model_id="")
                )
