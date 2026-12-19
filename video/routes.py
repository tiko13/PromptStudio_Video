"""Versioned API and standalone-page routes for Prompt Studio Video."""

import asyncio
import hashlib
import json
import os
import threading
import time
import uuid

from aiohttp import web
from server import PromptServer

from ..nodes.h3_motion_context import native_masks_available
from .compiler import compile_prompt
from .prompt_advisories import prompt_advisories
from .rewriter_review import review_rewrite
from .sampling_profiles import profile_catalog
from .reference_adapters import adapter_catalog
from .audio_mix import assemble_exact_audio, probe_input_audio
from .continuation import (
    CONTINUATION_CONTEXT_FRAMES,
    CONTINUATION_CONTEXT_SECONDS,
    annotated_output_path,
    assemble_generation_outputs,
    build_continuation_document,
    continuation_frame_plan,
    probe_video,
    resolve_output_path,
)
from .contracts import (
    ANCHOR_ROLES,
    AUDIO_RETENTION,
    CANVAS_MULTIPLE,
    CAMERA_TYPES,
    DEFAULT_CANVAS_MEGAPIXELS,
    FPS,
    MAX_FRAME_COUNT,
    MAX_CANVAS_MEGAPIXELS,
    MIN_CANVAS_MEGAPIXELS,
    MODES,
    POSTPROCESS_ROLES,
    REFERENCE_ROLES,
    TASK_TYPES,
    VISUAL_RETENTION,
    PromptDocumentError,
    default_document,
    effective_duration,
    frame_count_for_duration,
    normalize_document,
)
from .media import (
    MAX_REFERENCE_SECONDS,
    MAX_REFERENCE_TOTAL_SECONDS,
    MIN_REFERENCE_SECONDS,
)
from .director import director_chat, preview_changeset
from .extension_planner import plan_extension
from .default_setup import (
    default_model_setup_status,
    start_default_model_setup,
    workflow_setup_plan,
)
from .llm_provider import abort_generation, generation_status, run_operation, check_admission, job_ledger, job_status
from .store import (
    StoreConflictError,
    shared_transactional_store,
    _project_summary,
    read_project_store,
    read_project_query,
    maintain_project_store,
    read_workflow_store,
    update_project_store,
    update_workflow_store,
)


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_STORE_PATH = os.path.join(BASE_DIR, "user-data", "promptstudio_video_projects.json")
PROJECT_STORE_DIR = os.path.join(BASE_DIR, "user-data", "promptstudio_video_projects")
_HISTORY_STORAGE_STARTED = False
WORKFLOW_STORE_PATH = os.path.join(BASE_DIR, "user-data", "promptstudio_video_workflows.json")
STANDALONE_PAGE_PATH = os.path.join(BASE_DIR, "web", "prompt_studio_video.html")
STANDALONE_ALIAS_PATH = "/PromptStudioVideo"
MAX_DOCUMENT_REQUEST_BYTES = 2 * 1024 * 1024
MAX_PROJECT_REQUEST_BYTES = 100 * 1024 * 1024
MAX_WORKFLOW_REQUEST_BYTES = 100 * 1024 * 1024
MAX_DIRECTOR_REQUEST_BYTES = 2 * 1024 * 1024
MAX_CONTINUATION_REQUEST_BYTES = 256 * 1024
PROJECT_LOCK = asyncio.Lock()
WORKFLOW_LOCK = asyncio.Lock()
CONTINUATION_ASSEMBLY_LOCK = asyncio.Lock()
EXACT_AUDIO_ASSEMBLY_LOCK = asyncio.Lock()
DIRECTOR_JOBS = {}
DIRECTOR_TASKS = set()
MAX_DIRECTOR_JOBS = 32
STUDIO_PRESENCE_TIMEOUT_SECONDS = 8.0
STUDIO_HANDOFF_TIMEOUT_SECONDS = 60.0
STUDIO_BRIDGE_LOCK = threading.Lock()
STUDIO_PRESENCES = {}
STUDIO_HANDOFFS = {}


CAPABILITY = {
    "api_version": 1,
    "prompt_document_version": 1,
    "workflow_prefix": "[PSV]",
    "adapters": ["minimax_h3"],
    "node_types": ["PSV_MiniMaxH3Director"],
    "features": [
        "project_director",
        "selected_shot_director",
        "director_vision_attachments",
        "kobold_control",
        "studio_image_handoff",
        "native_video_continuation",
        "native_h3_soft_av_39",
        "unified_studio_shell",
        "default_workflow_setup",
        "shot_detail_timeline",
        "exact_audio_mix",
    ],
    "standalone_page": "/extensions/PromptStudio_Video/prompt_studio_video.html",
}


def _clean_studio_bridge(now=None):
    now = time.monotonic() if now is None else now
    expired_instances = [
        instance_id for instance_id, presence in STUDIO_PRESENCES.items()
        if now - presence["seen_at"] > STUDIO_PRESENCE_TIMEOUT_SECONDS
    ]
    for instance_id in expired_instances:
        STUDIO_PRESENCES.pop(instance_id, None)
    expired_handoffs = [
        request_id for request_id, handoff in STUDIO_HANDOFFS.items()
        if now - handoff["created_at"] > STUDIO_HANDOFF_TIMEOUT_SECONDS
    ]
    for request_id in expired_handoffs:
        STUDIO_HANDOFFS.pop(request_id, None)


def _studio_instances():
    with STUDIO_BRIDGE_LOCK:
        _clean_studio_bridge()
        return [
            {
                "instanceId": instance_id,
                "open": True,
                "openedAt": presence["opened_at"],
                "activeProjectId": presence["active_project_id"],
                "projectName": presence["project_name"],
                "projectEmpty": presence.get("project_empty", False),
            }
            for instance_id, presence in STUDIO_PRESENCES.items()
        ]


async def promptstudio_video_capabilities(_request):
    return web.json_response({**CAPABILITY, "studio_instances": _studio_instances(),
                              "sampling_profiles": profile_catalog(), "timeline_guides": True,
                              "reference_adapters": True, "content_loras": True})


async def promptstudio_video_adapters(_request):
    try:
        adapter_type = _request.query.get("type", "*")
        if len(adapter_type) > 256:
            raise ValueError("Adapter Type is too long")
        return web.json_response(await asyncio.to_thread(adapter_catalog, adapter_type))
    except (OSError, ValueError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


def _bridge_text(value, name, maximum=256, required=False):
    text = str(value or "").strip()
    if required and not text:
        raise ValueError(f"{name} is required")
    if len(text) > maximum:
        raise ValueError(f"{name} exceeds {maximum} characters")
    return text


async def promptstudio_video_presence(request):
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        instance_id = _bridge_text(data.get("instanceId"), "instanceId", 128, required=True)
        now = time.monotonic()
        handoffs = []
        with STUDIO_BRIDGE_LOCK:
            _clean_studio_bridge(now)
            if data.get("open"):
                STUDIO_PRESENCES[instance_id] = {
                    "seen_at": now,
                    "opened_at": float(data.get("openedAt") or 0),
                    "active_project_id": _bridge_text(data.get("activeProjectId"), "activeProjectId", 128),
                    "project_name": _bridge_text(data.get("projectName"), "projectName", 256),
                    "project_empty": data.get("projectEmpty") is True,
                }
                for request_id, handoff in STUDIO_HANDOFFS.items():
                    if handoff["target_instance_id"] != instance_id or handoff["status"] != "pending":
                        continue
                    handoff["status"] = "delivered"
                    handoffs.append({"requestId": request_id, "image": handoff["image"]})
            else:
                STUDIO_PRESENCES.pop(instance_id, None)
        return web.json_response({"ok": True, "handoffs": handoffs})
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def promptstudio_video_handoff_create(request):
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        request_id = _bridge_text(data.get("requestId"), "requestId", 128, required=True)
        target_instance_id = _bridge_text(data.get("targetInstanceId"), "targetInstanceId", 128, required=True)
        image = data.get("image")
        if not isinstance(image, dict) or not str(image.get("url") or "").startswith("/"):
            raise ValueError("image must contain a same-server URL")
        now = time.monotonic()
        with STUDIO_BRIDGE_LOCK:
            _clean_studio_bridge(now)
            if target_instance_id not in STUDIO_PRESENCES:
                return web.json_response({"error": "Video Studio is no longer open."}, status=409)
            STUDIO_HANDOFFS[request_id] = {
                "created_at": now,
                "target_instance_id": target_instance_id,
                "image": image,
                "status": "pending",
                "result": None,
                "error": "",
            }
        return web.json_response({"ok": True}, status=202)
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def promptstudio_video_handoff_result(request):
    request_id = _bridge_text(request.match_info.get("request_id"), "requestId", 128, required=True)
    with STUDIO_BRIDGE_LOCK:
        _clean_studio_bridge()
        handoff = STUDIO_HANDOFFS.get(request_id)
        if handoff is None:
            return web.json_response({"error": "Image handoff was not found or expired."}, status=404)
        if handoff["status"] != "complete":
            return web.json_response({"status": handoff["status"]}, status=202)
        STUDIO_HANDOFFS.pop(request_id, None)
        return web.json_response({
            "ok": not handoff["error"],
            "result": handoff["result"] or {},
            "error": handoff["error"],
        })


async def promptstudio_video_handoff_complete(request):
    try:
        request_id = _bridge_text(request.match_info.get("request_id"), "requestId", 128, required=True)
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        with STUDIO_BRIDGE_LOCK:
            _clean_studio_bridge()
            handoff = STUDIO_HANDOFFS.get(request_id)
            if handoff is None:
                return web.json_response({"error": "Image handoff was not found or expired."}, status=404)
            handoff["status"] = "complete"
            handoff["result"] = data.get("result") if isinstance(data.get("result"), dict) else {}
            handoff["error"] = _bridge_text(data.get("error"), "error", 2048)
        return web.json_response({"ok": True})
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def promptstudio_video_page(_request):
    return web.FileResponse(STANDALONE_PAGE_PATH)


async def promptstudio_video_config(_request):
    return web.json_response({
        "document_version": 1,
        "fps": FPS,
        "maximum_frames": MAX_FRAME_COUNT,
        "canvas": {
            "multiple": CANVAS_MULTIPLE,
            "default_megapixels": DEFAULT_CANVAS_MEGAPIXELS,
            "minimum_megapixels": MIN_CANVAS_MEGAPIXELS,
            "maximum_megapixels": MAX_CANVAS_MEGAPIXELS,
        },
        "standard_duration_seconds": {"minimum": 5, "maximum": 15},
        "experimental_duration_seconds": {"maximum": MAX_FRAME_COUNT / FPS},
        "reference_duration_seconds": {
            "minimum": MIN_REFERENCE_SECONDS,
            "maximum": MAX_REFERENCE_SECONDS,
            "maximum_total": MAX_REFERENCE_TOTAL_SECONDS,
        },
        "reference_limits": {
            "images": 9, "videos": 3, "audio_tracks": 3, "active_items": 12,
            "exact_audio_assets": 32,
        },
        "modes": sorted(MODES),
        "anchor_roles": sorted(ANCHOR_ROLES),
        "reference_roles": sorted(REFERENCE_ROLES),
        "postprocess_roles": sorted(POSTPROCESS_ROLES),
        "camera_types": sorted(CAMERA_TYPES),
        "task_types": sorted(TASK_TYPES),
        "visual_retention": sorted(VISUAL_RETENTION),
        "audio_retention": sorted(AUDIO_RETENTION),
        "default_document": default_document(),
        "aspect_presets": [
            {"label": "Landscape 16:9", "width": 1344, "height": 768},
            {"label": "Portrait 9:16", "width": 768, "height": 1344},
            {"label": "Square 1:1", "width": 1024, "height": 1024},
            {"label": "Classic 4:3", "width": 1152, "height": 864},
            {"label": "Portrait 3:4", "width": 864, "height": 1152},
        ],
    })


async def promptstudio_video_runtime_health(_request):
    prompt_worker_alive = any(
        thread.is_alive()
        and (
            "prompt_worker" in thread.name.casefold()
            or getattr(getattr(thread, "_target", None), "__name__", "") == "prompt_worker"
        )
        for thread in threading.enumerate()
    )
    return web.json_response({"prompt_worker_alive": prompt_worker_alive})


async def _document_body(request):
    if request.content_length is not None and request.content_length > MAX_DOCUMENT_REQUEST_BYTES:
        raise ValueError("Video document request exceeds the 2 MB limit")
    data = await request.json()
    if not isinstance(data, dict):
        raise ValueError("JSON body must be an object")
    value = data.get("document", data)
    return normalize_document(value)


def _document_response(document, include_prompt=False):
    response = {
        "valid": True,
        "document": document,
        "resolved_mode": document["resolved_mode"],
        "frame_count": frame_count_for_duration(document["duration_seconds"]),
        "effective_duration": effective_duration(document),
        "advisories": prompt_advisories(document),
    }
    if include_prompt:
        response["compiled_prompt"] = compile_prompt(document)
        try:
            response["settings_prompt"] = compile_prompt(document, use_override=False)
            response["settings_prompt_error"] = ""
        except PromptDocumentError as exc:
            if not document.get("prompt_override"):
                raise
            response["settings_prompt"] = ""
            response["settings_prompt_error"] = str(exc)
        response["prompt_is_override"] = bool(document.get("prompt_override"))
    return response


async def promptstudio_video_validate(request):
    try:
        return web.json_response(_document_response(await _document_body(request)))
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        return web.json_response({"valid": False, "error": str(exc), "code": "invalid_document"}, status=400)


async def promptstudio_video_compile(request):
    try:
        return web.json_response(_document_response(await _document_body(request), include_prompt=True))
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        return web.json_response({"valid": False, "error": str(exc), "code": "invalid_document"}, status=400)


async def promptstudio_video_rewriter_review(request):
    try:
        data = await _director_body(request)
        return web.json_response(review_rewrite(data.get("document"), data.get("draft"), data.get("adapter", "8b")))
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def promptstudio_video_continuation_prepare(request):
    try:
        if not native_masks_available():
            raise ValueError(
                "Continue video requires current ComfyUI native MiniMax H3 nested mask support"
            )
        if request.content_length is not None and request.content_length > MAX_CONTINUATION_REQUEST_BYTES:
            raise ValueError("Continuation request exceeds the 256 KB limit")
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        source_path, source = await asyncio.to_thread(resolve_output_path, data.get("source"))
        source_info = await asyncio.to_thread(probe_video, source_path)
        timing = continuation_frame_plan(
            data.get("duration_seconds", 5),
            data.get("context_frames", CONTINUATION_CONTEXT_FRAMES),
        )
        document = build_continuation_document(
            data.get("document"),
            data.get("brief"),
            data.get("duration_seconds", 5),
            timing["context_frames"],
            extension_document=data.get("extension_document"),
        )
        if source_info["duration"] + 1 / FPS < timing["context_seconds"]:
            raise ValueError("The source video is shorter than the 39-frame Soft AV context")
        if abs(float(source_info["fps"]) - FPS) > 0.01:
            raise ValueError(f"Continue video requires a {FPS:g} fps CFR source")
        if (
            int(source_info["width"]) != int(document["width"])
            or int(source_info["height"]) != int(document["height"])
        ):
            raise ValueError(
                "The source video dimensions do not match the saved H3 generation canvas"
            )
        response = _document_response(document, include_prompt=True)
        # The Director/sampler renders the context-prefixed sample duration.
        # Video Studio presents and accounts for only the newly generated tail.
        response["sample_frame_count"] = response["frame_count"]
        response["sample_effective_duration"] = response["effective_duration"]
        response["frame_count"] = timing["delivered_frames"]
        response["effective_duration"] = timing["delivered_duration"]
        response["continuation"] = {
            "engine": "native_h3_soft_av_39",
            "context_frames": CONTINUATION_CONTEXT_FRAMES,
            "context_seconds": CONTINUATION_CONTEXT_SECONDS,
            "trim_frames": CONTINUATION_CONTEXT_FRAMES,
            "video_latent_steps": 12,
            "audio_latent_steps": 65,
            "audio_feather_steps": 8,
            "visual_assembly": "full_overlap_linear_blend",
            "audio_assembly": "incoming_overlap_ownership",
            "context_format": "promptstudio_h3_av_tail_v3",
            "source_video": annotated_output_path(source),
            "source_duration": source_info["duration"],
            "source_has_audio": source_info["has_audio"],
            "structured": isinstance(data.get("extension_document"), dict),
        }
        return web.json_response(response)
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        return web.json_response({"valid": False, "error": str(exc), "code": "invalid_continuation"}, status=400)
    except Exception as exc:
        return web.json_response({"valid": False, "error": str(exc), "code": "continuation_failed"}, status=500)


async def promptstudio_video_continuation_assemble(request):
    try:
        if request.content_length is not None and request.content_length > MAX_CONTINUATION_REQUEST_BYTES:
            raise ValueError("Continuation assembly request exceeds the 256 KB limit")
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        sources = data.get("sources")
        if not isinstance(sources, list):
            raise ValueError("Continuation assembly sources must be a list")
        async with CONTINUATION_ASSEMBLY_LOCK:
            output = await asyncio.to_thread(
                assemble_generation_outputs,
                sources,
                data.get("project_id"),
                data.get("generation_id"),
            )
        return web.json_response({"ok": True, "output": output})
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"ok": False, "error": str(exc), "code": "invalid_assembly"}, status=400)
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc), "code": "assembly_failed"}, status=500)


async def promptstudio_video_audio_mix(request):
    try:
        if request.content_length is not None and request.content_length > MAX_DOCUMENT_REQUEST_BYTES:
            raise ValueError("Exact audio request exceeds the 2 MB limit")
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        document = normalize_document(data.get("document"))
        async with EXACT_AUDIO_ASSEMBLY_LOCK:
            output = await asyncio.to_thread(
                assemble_exact_audio,
                data.get("source"),
                document,
                data.get("project_id"),
                data.get("generation_id"),
            )
        return web.json_response({"ok": True, "output": output})
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        return web.json_response({"ok": False, "error": str(exc), "code": "invalid_audio_mix"}, status=400)
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc), "code": "audio_mix_failed"}, status=500)


async def promptstudio_video_audio_probe(request):
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        result = await asyncio.to_thread(probe_input_audio, data.get("path"))
        return web.json_response({"ok": True, **result})
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"ok": False, "error": str(exc), "code": "invalid_audio"}, status=400)
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc), "code": "audio_probe_failed"}, status=500)


async def _store_payload(request):
    # Keep Video usable with older installations of the shared store.
    reader = getattr(shared_transactional_store(), "read_store_payload", None)
    return await reader(request) if reader else await request.json()


async def promptstudio_video_projects_get(request):
    try:
        data, status = await asyncio.to_thread(read_project_query, PROJECT_STORE_PATH, PROJECT_STORE_DIR, request.query)
        if _HISTORY_STORAGE_STARTED:
            shared_transactional_store().schedule_maintenance(PROJECT_STORE_DIR, "projectFiles", "project")
        if status == 204:
            return web.Response(status=204, headers={"X-PromptStudio-Revision": str(data["revision"])})
        return await asyncio.to_thread(web.json_response, data, status=status)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def promptstudio_video_projects_put(request):
    try:
        if request.content_length is not None and request.content_length > MAX_PROJECT_REQUEST_BYTES:
            raise ValueError("Video project store exceeds the 100 MB limit")
        data = await _store_payload(request)
        async with PROJECT_LOCK:
            saved = await asyncio.to_thread(update_project_store, PROJECT_STORE_PATH, data, PROJECT_STORE_DIR)
        if _HISTORY_STORAGE_STARTED:
            shared_transactional_store().schedule_maintenance(PROJECT_STORE_DIR, "projectFiles", "project")
        return web.json_response({"ok": True, "revision": saved["revision"]})
    except StoreConflictError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def promptstudio_video_storage(request):
    service = shared_transactional_store()
    try:
        if request.method == "GET":
            return web.json_response(await asyncio.to_thread(service.storage_status, PROJECT_STORE_DIR, "projectFiles", "project", request.query.get("checkpoint")))
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("Storage request must be an object")
        async with PROJECT_LOCK:
            if data.get("action") == "optimize":
                result = await asyncio.to_thread(service.maintain_storage, PROJECT_STORE_DIR, "projectFiles", "project")
            elif data.get("action") == "restore":
                result = await asyncio.to_thread(service.restore_record, PROJECT_STORE_DIR, "projectFiles", "project",
                    int(data["checkpoint"]), str(data["record_id"]), int(data["revision"]), summary_builder=_project_summary)
                result = {"revision": result["revision"]}
            else:
                raise ValueError("Unknown storage action")
        return web.json_response({"ok": True, **result})
    except service.RevisionConflictError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except (ValueError, KeyError, TypeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def promptstudio_video_projects_maintenance(request):
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("Maintenance request must be an object")
        async with PROJECT_LOCK:
            result = await asyncio.to_thread(maintain_project_store, PROJECT_STORE_PATH, PROJECT_STORE_DIR,
                                             data.get("offset", 0), data.get("limit", 100))
        return web.json_response(result)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def promptstudio_video_workflows_get(_request):
    try:
        async with WORKFLOW_LOCK:
            data = await asyncio.to_thread(read_workflow_store, WORKFLOW_STORE_PATH)
        return await asyncio.to_thread(web.json_response, data)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def promptstudio_video_workflows_put(request):
    try:
        if request.content_length is not None and request.content_length > MAX_WORKFLOW_REQUEST_BYTES:
            raise ValueError("Video workflow store exceeds the 100 MB limit")
        data = await _store_payload(request)
        async with WORKFLOW_LOCK:
            saved = await asyncio.to_thread(update_workflow_store, WORKFLOW_STORE_PATH, data)
        return web.json_response({"ok": True, "revision": saved["revision"]})
    except StoreConflictError as exc:
        return web.json_response({"error": str(exc)}, status=409)
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def promptstudio_video_default_workflows_get(request):
    try:
        return web.json_response(await asyncio.to_thread(workflow_setup_plan, bundle=request.query.get("bundle", "legacy")))
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def promptstudio_video_default_setup_post(request):
    try:
        data = await request.json() if request.can_read_body else {}
        if not isinstance(data, dict):
            raise ValueError("Setup request must be an object")
        return web.json_response(await asyncio.to_thread(start_default_model_setup, bundle=data.get("bundle", "legacy")))
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def promptstudio_video_default_setup_get(request):
    try:
        return web.json_response(default_model_setup_status(request.query.get("job_id")))
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)


async def _director_body(request):
    if request.content_length is not None and request.content_length > MAX_DIRECTOR_REQUEST_BYTES:
        raise ValueError("Video Director request exceeds the 2 MB limit")
    data = await request.json()
    if not isinstance(data, dict):
        raise ValueError("JSON body must be an object")
    return data


def _prune_director_jobs():
    if len(DIRECTOR_JOBS) < MAX_DIRECTOR_JOBS:
        return
    finished = sorted(
        (
            (job_id, job)
            for job_id, job in DIRECTOR_JOBS.items()
            if job["status"] in {"complete", "failed", "cancelled"}
        ),
        key=lambda item: item[1].get("finished_at", item[1]["created_at"]),
    )
    for job_id, _job in finished[: max(1, len(DIRECTOR_JOBS) - MAX_DIRECTOR_JOBS + 1)]:
        DIRECTOR_JOBS.pop(job_id, None)


async def _run_director_job(job_id, data):
    job = DIRECTOR_JOBS[job_id]
    failure = None

    def update_progress(progress):
        job["director_progress"] = dict(progress)
        job_ledger().update(job_id, studio="video", phase=progress.get("phase"))

    def run_director(value):
        if job.get("cancelled"):
            raise asyncio.CancelledError()
        job["status"] = "running"
        job["started_at"] = time.time()
        job_ledger().update(job_id, studio="video", phase="prompt_processing")
        operation = plan_extension if job.get("kind") == "extension_plan" else director_chat
        return operation(value, update_progress)

    try:
        result = await run_operation(
            data, run_director, cancellation_check=lambda: bool(job.get("cancelled")),
            job_context={"studio": "video", "job_id": job_id},
        )
        if not job.get("cancelled"):
            job["result"] = result
            job["status"] = "complete"
    except asyncio.CancelledError:
        job["status"] = "cancelled"
    except Exception as exc:
        failure = exc
        if not job.get("cancelled"):
            job["status"] = "failed"
            job["error"] = str(exc) or exc.__class__.__name__
    finally:
        job["finished_at"] = time.time()
        job_ledger().update(job_id, studio="video", state=job["status"], error=failure,
                            cancellation_requested=bool(job.get("cancelled")))


def _start_director_job(data, *, kind="director"):
    fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    requested_job_id = str(data.get("job_id") or "").strip()
    if requested_job_id:
        if len(requested_job_id) > 128 or not all(
            character.isascii() and (character.isalnum() or character == "-")
            for character in requested_job_id
        ):
            raise ValueError("Director job ID is invalid")
        if requested_job_id in DIRECTOR_JOBS:
            existing = DIRECTOR_JOBS[requested_job_id]
            if existing.get("kind", "director") != kind or (kind == "extension_plan" and existing.get("request_fingerprint") != fingerprint):
                raise ValueError("This job ID already belongs to a different request")
            return requested_job_id
    _prune_director_jobs()
    check_admission(local_full=len(DIRECTOR_JOBS) >= MAX_DIRECTOR_JOBS)
    job_id = requested_job_id or str(uuid.uuid4())
    job_ledger().start(job_id, studio="video", kind=kind, data=data)
    DIRECTOR_JOBS[job_id] = {
        "kind": kind,
        "request_fingerprint": fingerprint,
        "status": "queued",
        "created_at": time.time(),
        "provider_settings": {
            "llm_provider": data.get("llm_provider"),
            "kobold_url": data.get("kobold_url"),
            "ollama_url": data.get("ollama_url"),
            "ollama_model": data.get("ollama_model"),
            "llamacpp_url": data.get("llamacpp_url"),
            "llamacpp_model": data.get("llamacpp_model"),
            "thinking_mode": data.get("thinking_mode"),
        },
    }
    task = asyncio.create_task(_run_director_job(job_id, data))
    DIRECTOR_JOBS[job_id]["task"] = task
    DIRECTOR_TASKS.add(task)
    task.add_done_callback(DIRECTOR_TASKS.discard)
    return job_id


async def _cancel_director_job(job_id):
    job = DIRECTOR_JOBS.get(job_id)
    if job is None:
        raise ValueError("Director job was not found")
    job["cancelled"] = True
    job["status"] = "cancelled"
    job["finished_at"] = time.time()
    job_ledger().update(job_id, studio="video", state="cancelled", cancellation_requested=True)
    task = job.get("task")
    if task and not task.done():
        task.cancel()
    return {"job_id": job_id, "status": "cancelled", "provider_aborted": False}


def _llm_error_response(exc):
    payload = {"error": str(exc)}
    if getattr(exc, "code", None):
        payload.update(code=exc.code, retryable=bool(getattr(exc, "retryable", False)))
    return web.json_response(payload, status=getattr(exc, "status", 502))


async def _shutdown_director_jobs(_application):
    for job_id, job in DIRECTOR_JOBS.items():
        if job.get("status") in {"queued", "running"}:
            job["cancelled"] = True
            job["status"] = "cancelled"
            job_ledger().update(job_id, studio="video", state="interrupted", code="server_restarted")
    tasks = tuple(DIRECTOR_TASKS)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def promptstudio_video_director_chat(request):
    try:
        data = await _director_body(request)
        if data.get("async") is True:
            job_id = _start_director_job(data)
            return web.json_response({"job_id": job_id, "status": "queued"}, status=202)
        result = await run_operation(data, director_chat)
        return web.json_response(result)
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return _llm_error_response(exc)


async def promptstudio_video_extension_plan(request):
    try:
        data = await _director_body(request)
        if not str(data.get("brief") or "").strip():
            raise ValueError("Describe what should happen in the extension")
        continuation_frame_plan(data.get("duration_seconds", 5))
        normalize_document(data.get("document"))
        job_id = _start_director_job(data, kind="extension_plan")
        return web.json_response({"job_id": job_id, "status": DIRECTOR_JOBS[job_id]["status"]}, status=202)
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return _llm_error_response(exc)


async def promptstudio_video_extension_plan_status(request):
    recovered = job_status(request.match_info.get("job_id", ""))
    if recovered and recovered["job"]["kind"] == "extension_plan" and request.match_info.get("job_id", "") not in DIRECTOR_JOBS:
        return web.json_response(recovered)
    if DIRECTOR_JOBS.get(request.match_info.get("job_id", ""), {}).get("kind") != "extension_plan":
        return web.json_response({"error": "Extension plan was not found"}, status=404)
    return await promptstudio_video_director_status(request)


async def promptstudio_video_extension_plan_cancel(request):
    if DIRECTOR_JOBS.get(request.match_info.get("job_id", ""), {}).get("kind") != "extension_plan":
        return web.json_response({"error": "Extension plan was not found"}, status=404)
    return await promptstudio_video_director_cancel(request)


async def promptstudio_video_director_status(request):
    job_id = request.match_info.get("job_id", "")
    job = DIRECTOR_JOBS.get(job_id)
    if job is None:
        recovered = job_status(job_id)
        if recovered:
            return web.json_response(recovered)
        return web.json_response({"error": "Director job was not found"}, status=404)
    response = {"status": job["status"], "job": job_ledger().get(job_id, studio="video")}
    if job["status"] == "running":
        if job.get("director_progress"):
            response["director_progress"] = dict(job["director_progress"])
        try:
            response["provider_status"] = await asyncio.to_thread(
                generation_status, job["provider_settings"]
            )
        except Exception:
            provider = str(job["provider_settings"].get("llm_provider") or "koboldcpp").strip().casefold()
            response["provider_status"] = {
                "provider": provider,
                "reachable": False,
                "busy": None,
            }
    elif job["status"] == "complete":
        response["result"] = job.get("result")
    elif job["status"] in {"failed", "cancelled"}:
        response["error"] = job.get("error") or "Director request failed"
    return web.json_response(response)


async def promptstudio_video_director_cancel(request):
    try:
        return web.json_response(await _cancel_director_job(request.match_info.get("job_id", "")))
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=404)


async def promptstudio_video_director_preview(request):
    try:
        data = await _director_body(request)
        return web.json_response(preview_changeset(data.get("document"), data.get("proposal")))
    except (ValueError, PromptDocumentError, json.JSONDecodeError) as exc:
        status = 409 if "changed after this proposal" in str(exc) else 400
        return web.json_response({"valid": False, "error": str(exc)}, status=status)


async def promptstudio_video_kobold_status(request):
    try:
        data = await _director_body(request)
        data["llm_provider"] = "koboldcpp"
        return web.json_response(await asyncio.to_thread(generation_status, data))
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return _llm_error_response(exc)


async def promptstudio_video_llm_status(request):
    try:
        data = await _director_body(request)
        return web.json_response(await asyncio.to_thread(generation_status, data))
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return _llm_error_response(exc)


async def promptstudio_video_kobold_abort(request):
    try:
        data = await _director_body(request)
        return web.json_response(await asyncio.to_thread(abort_generation, data))
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return _llm_error_response(exc)


async def promptstudio_video_llm_abort(request):
    try:
        data = await _director_body(request)
        return web.json_response(await asyncio.to_thread(abort_generation, data))
    except (ValueError, json.JSONDecodeError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return _llm_error_response(exc)


async def _optimize_history_on_startup(_application):
    global _HISTORY_STORAGE_STARTED
    _HISTORY_STORAGE_STARTED = True
    shared_transactional_store().schedule_maintenance(PROJECT_STORE_DIR, "projectFiles", "project", PROJECT_STORE_PATH)


def register_routes():
    """Register after ComfyUI has created its PromptServer singleton."""
    server = getattr(PromptServer, "instance", None)
    if server is None:
        return False
    routes = server.routes
    shutdown = getattr(getattr(server, "app", None), "on_shutdown", None)
    if shutdown is not None and _shutdown_director_jobs not in shutdown:
        shutdown.append(_shutdown_director_jobs)
    routes.get("/promptstudio-video/capabilities")(promptstudio_video_capabilities)
    routes.get("/promptstudio-video/adapters")(promptstudio_video_adapters)
    routes.post("/promptstudio-video/studio-presence")(promptstudio_video_presence)
    routes.post("/promptstudio-video/studio-handoff")(promptstudio_video_handoff_create)
    routes.get("/promptstudio-video/studio-handoff/{request_id}")(promptstudio_video_handoff_result)
    routes.post("/promptstudio-video/studio-handoff/{request_id}")(promptstudio_video_handoff_complete)
    routes.get(STANDALONE_ALIAS_PATH)(promptstudio_video_page)
    routes.get("/promptstudio-video/config")(promptstudio_video_config)
    routes.get("/promptstudio-video/runtime-health")(promptstudio_video_runtime_health)
    routes.post("/promptstudio-video/document/validate")(promptstudio_video_validate)
    routes.post("/promptstudio-video/document/compile")(promptstudio_video_compile)
    routes.post("/promptstudio-video/rewriter/review")(promptstudio_video_rewriter_review)
    routes.post("/promptstudio-video/continuations/prepare")(promptstudio_video_continuation_prepare)
    routes.post("/promptstudio-video/continuations/assemble")(promptstudio_video_continuation_assemble)
    routes.post("/promptstudio-video/audio-mix")(promptstudio_video_audio_mix)
    routes.post("/promptstudio-video/media/audio-probe")(promptstudio_video_audio_probe)
    routes.get("/promptstudio-video/projects")(promptstudio_video_projects_get)
    routes.get("/promptstudio-video/projects/storage")(promptstudio_video_storage)
    routes.post("/promptstudio-video/projects/storage")(promptstudio_video_storage)
    routes.put("/promptstudio-video/projects")(promptstudio_video_projects_put)
    routes.post("/promptstudio-video/projects/maintenance")(promptstudio_video_projects_maintenance)
    routes.get("/promptstudio-video/workflows")(promptstudio_video_workflows_get)
    routes.put("/promptstudio-video/workflows")(promptstudio_video_workflows_put)
    routes.get("/promptstudio-video/default-workflows")(promptstudio_video_default_workflows_get)
    routes.get("/promptstudio-video/default-setup")(promptstudio_video_default_setup_get)
    routes.post("/promptstudio-video/default-setup")(promptstudio_video_default_setup_post)
    routes.post("/promptstudio-video/director/chat")(promptstudio_video_director_chat)
    routes.post("/promptstudio-video/continuations/plan")(promptstudio_video_extension_plan)
    routes.get("/promptstudio-video/continuations/plan/{job_id}")(promptstudio_video_extension_plan_status)
    routes.post("/promptstudio-video/continuations/plan/{job_id}/cancel")(promptstudio_video_extension_plan_cancel)
    routes.get("/promptstudio-video/director/chat/{job_id}")(promptstudio_video_director_status)
    routes.post("/promptstudio-video/director/chat/{job_id}/cancel")(promptstudio_video_director_cancel)
    routes.post("/promptstudio-video/director/preview")(promptstudio_video_director_preview)
    routes.post("/promptstudio-video/llm/status")(promptstudio_video_llm_status)
    routes.post("/promptstudio-video/llm/abort")(promptstudio_video_llm_abort)
    routes.post("/promptstudio-video/kobold/status")(promptstudio_video_kobold_status)
    routes.post("/promptstudio-video/kobold/abort")(promptstudio_video_kobold_abort)
    return True


register_routes()
if PromptServer is not None and getattr(PromptServer, "instance", None) is not None:
    startup = getattr(getattr(PromptServer.instance, "app", None), "on_startup", None)
    if startup is not None:
        startup.append(_optimize_history_on_startup)
