"""Opt-in real llama.cpp vision checks using temporary, synthetic test charts.

Use a directly loaded local vision model. The real attachment loader reads a
temporary input root. No user media, uploads, saved projects or renders.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
import urllib.request
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video import director
from video.director_vision import load_vision_images


def http(url, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--llama", default="http://127.0.0.1:8080")
    parser.add_argument("--output", type=Path, default=Path("test-results/grounding-live.json"))
    args = parser.parse_args()
    models = http(args.llama + "/v1/models")["data"]
    model, = [m["id"] for m in models if m.get("status", {}).get("value") == "loaded"]

    def generate(data, messages, images):
        assert len(images) == 1
        messages[-1]["content"] = [{"type": "text", "text": messages[-1]["content"]},
                                   {"type": "image_url", "image_url": {"url": images[0]["data_uri"]}}]
        body = {"model": model, "messages": messages, "max_tokens": data["max_response_tokens"],
                "temperature": data["temperature"], "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {"type": "json_schema", "json_schema": {
                    "name": "prompt_studio_response", "strict": True, "schema": data["_response_schema"]}}}
        return http(args.llama + "/v1/chat/completions", body)["choices"][0]["message"]["content"]

    reports = []
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as folder, patch("video.director_vision._input_path",
            side_effect=lambda name: str(Path(folder) / name)), patch("video.director.generate_chat", generate):
        for name, usage, color, kind in [
                ("opening", "first_frame", "red", "circle"), ("closing", "last_frame", "blue", "square"),
                ("object", "subject", "green", "square"), ("palette", "style", "red", "square"),
                ("environment", "scene", "blue", "sky"), ("context", "describe", "green", "circle"),
                ("two", "subject", "red", "pair"), ("blank", "first_frame", "white", "empty")]:
            chart = Image.new("RGB", (640, 384), "white")
            draw = ImageDraw.Draw(chart)
            if kind == "sky":
                draw.rectangle((0, 0, 640, 260), fill="#2895ef")
                draw.rectangle((0, 261, 640, 384), fill="#2f9826")
            elif kind in ("circle", "square"):
                shape = draw.ellipse if kind == "circle" else draw.rectangle
                shape((196, 68, 444, 316), fill=color)
            elif kind == "pair":
                draw.ellipse((48, 80, 272, 304), fill="red")
                draw.ellipse((368, 80, 592, 304), fill="blue")
            chart.save(Path(folder) / "fixture.png")
            attachments, pixels = load_vision_images([{"id": name, "name": "woman.jpg",
                                                       "path": "fixture.png", "usage": usage}])
            report = {"case": name, "model": model}
            try:
                observation, = director._ground_vision_images({}, attachments, pixels)
                report["output"] = observation
                facts = observation["observations"].casefold()
                candidates = observation["subject_candidates"]
                assert color in facts, facts
                assert not re.search(r"\b(?:woman|man|child|girl|boy)\b", facts), facts
                if usage not in ("first_frame", "last_frame", "subject") or kind == "empty":
                    assert not candidates, candidates
                elif kind == "pair":
                    assert len(candidates) == 2, candidates
                    assert "left" in candidates[0]["location"] and "right" in candidates[1]["location"], candidates
                    assert "blue" in facts
                else:
                    assert len(candidates) == 1, candidates
                report["passed"] = True
            except Exception as exc:
                report.update(passed=False, error=str(exc))
            reports.append(report)
            args.output.write_text(json.dumps(reports, indent=2), encoding="utf-8")
            print(name, report["passed"], report.get("error", ""), flush=True)
    if not all(report["passed"] for report in reports):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
