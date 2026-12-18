"""Director contracts at vision, intent, review, preview and compiler boundaries."""
import copy
import json
import unittest
from unittest.mock import patch

from video.compiler import compile_prompt
from video.contracts import default_document, normalize_document
from video.director import (
    _committed_observations, _reference_subject_candidates_by_id, _dialogue_additions, _task_types,
    _canonicalize_requested_dialogue_literals, _requested_performances,
    _replace_subject_aliases, _retention_analysis, _canonicalize_private_subject_selectors,
    _validate_private_subject_selectors,
    _canonicalize_requested_dialogue_speakers, _director_turn_router_history,
    _ground_vision_images, _parse_vision_grounding, _validate_requested_exact_literals,
    _validate_protected_content_with_authority, build_provider_messages, director_chat, preview_changeset,
)
from video.director_planning import REVIEW_SCHEMA
from video.rewriter_review import review_rewrite


def line(number, text):
    return {"type": "dialogue", "speaker": f"<Subject {number}>", "speaker_id": f"S{number}",
            "text": text, "language": "English"}


def payload(content):
    return {"document": default_document(), "scope": "project",
            "messages": [{"role": "user", "content": content}]}


def observations(facts, subjects):
    return json.dumps({"images": [{"index": 1, "observations": facts, "subjects": subjects}]})


class DirectorReliabilityTests(unittest.TestCase):
    def test_long_instruction_is_identical_at_route_and_author(self):
        message = "Start. " + "rain. " * 3900 + 'Then display "OPEN".'
        data = payload(message)
        self.assertEqual(_director_turn_router_history(data)[-1]["content"], message)
        self.assertEqual(build_provider_messages(data)[0][-1]["content"], message)
        for limit in (4000, 8000):
            with patch("video.director.generate_chat") as model, self.assertRaisesRegex(ValueError, "current Director instruction"):
                director_chat({**data, "context_budget_chars": limit})
            model.assert_not_called()

    def test_empty_scene_and_nonidentity_roles(self):
        for usage in ("scene", "style", "describe", "action", "pose", "camera", "storyboard",
                      "first_frame", "last_frame", "subject"):
            attachment = {"usage": usage, "name": "misleading-person.png", "id": "test"}
            result = _parse_vision_grounding(observations("Blue sky above a quiet sea.", []), [attachment])[0]
            self.assertEqual(result["subject_candidates"], [])
            self.assertNotIn("person", result["observations"])

    def test_vision_retries_malformed_profiles_without_reassigning_another_image(self):
        attachment = {"usage": "subject", "name": "person.png", "id": "test"}
        good = observations("A yellow bowl.", [{"name": "bowl", "grounded_attributes": {"other": "yellow"}}])
        for bad in (observations(12, []), observations("A bowl.", [{"name": None}]),
                    observations("A bowl.", [{"name": "bowl", "visual_selectors": [1]}]),
                    observations("A bowl.", [{"name": "bowl", "grounded_attributes": {"other": {}}}]),
                    observations("Two bowls.", [{"name": "bowl"}, {"name": "bowl"}])):
            with self.subTest(bad=bad), patch("video.director.generate_chat", side_effect=[bad, good]) as model:
                result = _ground_vision_images({}, [attachment], [{"base64": "dummy"}])
                self.assertEqual(result[0]["subject_candidates"][0]["name"], "bowl")
                self.assertEqual(model.call_count, 2)
                self.assertNotIn("person.png", model.call_args.args[1][-1]["content"])
        with patch("video.director.generate_chat", return_value="{}"), self.assertRaises((ValueError, RuntimeError)):
            _ground_vision_images({}, [attachment], [{}])

    def test_fixed_timeline_skips_planner_but_checks_actual_compilation(self):
        for scope in ("project", "shot"):
            data = payload("A red ball rolls downhill. No one is present.")
            data.update(scope=scope, selected_shot_id="shot-1")
            turn = {"route": "mutate", "confidence": 1, "timeline": "fixed"}
            reply = {"message": "A single take.", "proposal": {"summary": "Rolling ball", "operations": [
                {"op": "update_shot", "shot_id": "shot-1", "fields": {
                    "steps": [{"type": "action", "text": "The red ball rolls downhill."}]}}]}}
            with patch("video.director.generate_chat", side_effect=list(map(json.dumps, [turn, reply, {"issues": []}]))) as model:
                result = director_chat(data)
            self.assertEqual(result["validation_metrics"]["plan_source"], "fixed")
            self.assertEqual(model.call_count, 3)
            self.assertEqual(model.call_args.args[0]["_response_schema"], REVIEW_SCHEMA)
            reviewed = json.loads(model.call_args.args[1][-1]["content"])["result"]
            preview = preview_changeset(data["document"], result["proposal"])
            self.assertEqual(reviewed["compiled_prompt"], preview["compiled_prompt"])
            self.assertNotIn("subject_candidates", str(reviewed))
            self.assertNotIn("(S1)", preview["compiled_prompt"])

    def test_repeated_speaker_binding_uses_quoted_line_not_position(self):
        events = [line(2, "Old line."), line(1, "Yes."), line(2, "Hello."), line(2, "Thanks.")]
        data = payload('<Subject 1> says "Hello." <Subject 2> replies "Yes." <Subject 1> says "Thanks."')
        data["document"]["shots"][0]["steps"] = [copy.deepcopy(events[0])]
        proposal = {"operations": [{"op": "update_shot", "fields": {"steps": events}}]}
        bound = _canonicalize_requested_dialogue_speakers(proposal, data["document"], data)
        self.assertEqual([s["speaker_id"] for s in bound["operations"][0]["fields"]["steps"]], ["S2","S2","S1","S1"])
        self.assertEqual(events[1]["speaker_id"], "S1")
        with self.assertRaises(ValueError):
            _validate_requested_exact_literals({"shots": [{"steps": events}]}, payload('She says "Yes." then says "Yes."'))

    def test_protected_lines_cannot_be_swapped_between_surviving_shots_or_reordered(self):
        authority = {"protected_changes": dict.fromkeys(("speaker_ids", "lyrics", "dialogue", "visible_text"), "")}
        before = {"shots": [{"id": "one", "steps": [line(1, "A"), line(2, "B")]},
                            {"id": "two", "steps": [line(1, "C")]}]}
        for index in (0, 1):
            after = copy.deepcopy(before)
            x, y = after["shots"][0]["steps"], after["shots"][index]["steps"]
            x[0], y[-1] = y[-1], x[0]
            with self.assertRaisesRegex(ValueError, "same shot and order"):
                _validate_protected_content_with_authority(before, after, authority)

    def test_rewriter_preserves_speaker_cut_and_visible_text_placement(self):
        doc = normalize_document({"duration_seconds": 6, "shots": [
            {"id": "one", "start": 0, "steps": [line(1, "Hello."), line(2, "Wait.")],
             "visible_text": ["[Shot 3]"]}, {"id": "two", "start": 3, "steps": [line(1, "Go.")]}]})
        for shot in doc["shots"]:
            for step in shot["steps"]:
                step["speaker"] = {"S1": "Ann", "S2": "Joe"}[step["speaker_id"]]
        base = compile_prompt(doc)
        self.assertTrue(review_rewrite(doc, base)["eligible_for_proposal"])
        for bad in (base.replace("Hello.", "TMP").replace("Wait.", "Hello.").replace("TMP", "Wait."),
                    base.replace("(S1)", "(S2)", 1), base.replace("00:03.000", "00:02.500"),
                    base.replace("says", "sings", 1), base.replace('"[Shot 3]"', "") + ' "[Shot 3]"'):
            self.assertFalse(review_rewrite(doc, bad)["eligible_for_proposal"], bad)

    def test_speakers_numbered_by_first_vocal_appearance_in_shot_order(self):
        data = payload("Use both voices.")
        data["_shot_plan"] = {"timeline": [{"id": "early", "start": 0}, {"id": "late", "start": 2}]}
        ops = [{"op": "update_shot", "shot_id": "late", "fields": {"steps": [line(1, "Reply"), line(2, "Again")]}},
               {"op": "update_shot", "shot_id": "early", "fields": {"steps": [line(2, "First")]}}]
        result = _canonicalize_requested_dialogue_speakers({"operations": ops}, data["document"], data)
        self.assertEqual([[line["speaker_id"] for line in op["fields"]["steps"]] for op in result["operations"]],
                         [["S2", "S1"], ["S1"]])

    def test_reference_aliases_are_never_substituted_inside_literals_or_doubled(self):
        bindings = [{"source_token": "<Picture 1>", "token": "<Subject 1>", "visual_selectors": ["green square"]}]
        text = 'green square says "green square"'
        self.assertEqual(_replace_subject_aliases(text, bindings), '<Subject 1> says "green square"')
        with patch("video.director._reference_subject_bindings", return_value=bindings):
            for description in ("the green square", "the solid green square"):
                result = _canonicalize_private_subject_selectors(
                    {"summary": f"<Subject 1>, {description}, floats."},
                    {"resolved_mode": "ref2va"}, payload("Make it float."))
                self.assertEqual(result["summary"], "<Subject 1> floats.")
            shot = {"steps": [{"type": "action", "text":
                "<Subject 1>, the solid green square with clean edges, floats past <Subject 2>."}]}
            result = _canonicalize_private_subject_selectors(
                {"operations": [{"op": "add_shot", "shot": shot}]},
                {"resolved_mode": "ref2va"}, payload("Make it float."))
            self.assertEqual(result["operations"][0]["shot"]["steps"][0]["text"],
                             "<Subject 1>, with clean edges, floats past <Subject 2>.")
        retention = {"label": "<Subject 1>", "detail": "Shape kept.", "relationship": "fully_preserved",
                     "where": ["[Shot 1]", "[Shot 2]"]}
        self.assertEqual(_retention_analysis([retention])[0]["where"], "appears in [Shot 1], [Shot 2]")

    def test_base_frames_keep_grounded_nouns_instead_of_inventing_subject_tokens(self):
        text = "The tiny blue square grows."
        data = payload("Animate the square.")
        for roles in (["first_frame"], ["last_frame"], ["first_frame", "last_frame"]):
            with self.subTest(roles=roles):
                doc = normalize_document({"references": [
                    {"id": role, "path": role + ".png", "kind": "image", "roles": [role],
                     "subject_candidates": [{"name": "blue square", "visual_selectors": ["blue square"]}]}
                    for role in roles]})
                self.assertIn(doc["resolved_mode"], ("i2va", "l2va", "fl2va"))
                proposal = {"summary": text, "operations": [{"op": "update_shot", "fields": {
                    "steps": [{"type": "action", "text": text}]}}]}
                actual = _canonicalize_private_subject_selectors(proposal, doc, data)
                self.assertEqual(actual, proposal)
                _validate_private_subject_selectors(doc, None, data, proposal=actual)

    def test_keyframe_speaker_alias_keeps_the_picture_binding(self):
        doc = normalize_document({"references": [
            {"id": "end", "path": "end.png", "kind": "image", "roles": ["last_frame"],
             "subject_candidates": [{"name": "woman", "visual_selectors": ["woman in red"]}]}]})
        step = dict(line(1, "Done."), speaker="woman")
        proposal = {"operations": [{"op": "update_shot", "fields": {"steps": [step]}}]}
        result = _canonicalize_requested_dialogue_speakers(
            proposal, doc, payload('The woman in red says "Done."'))
        self.assertEqual(result["operations"][0]["fields"]["steps"][0]["speaker"],
                         "The woman shown in <Picture 1>")

    def test_empty_grounding_takes_priority_over_negated_person_in_prose(self):
        doc = normalize_document({"references": [
            {"id": "scene", "path": "empty.png", "kind": "image", "roles": ["subject"],
             "observed_visual_facts": "A lake without a person or dog in sight."}]})
        attachment = {"id": "a", "path": "empty.png", "reference_id": "scene", "usage": "subject"}
        self.assertFalse(_reference_subject_candidates_by_id(doc, {}))
        observed = {"attachment_id": "a", "usage": "subject", "subject_candidates": [],
                    "observations": "An empty room. A person is absent."}
        data = {"attachments": [attachment], "_vision_observations": [observed]}
        self.assertEqual(_reference_subject_candidates_by_id(doc, data), {"scene": []})
        for mismatch in ({"id": "b"}, {"path": "other.png"}, {"usage": "scene"}):
            self.assertEqual(list(_committed_observations(doc, {**data, "attachments": [{**attachment, **mismatch}]})), [])

    def test_bad_first_answer_can_recover_without_overwriting_sampling_defaults(self):
        data = payload("A silent wristwatch rotates on glass. Complete silence.")
        data.update(max_response_tokens=500, temperature=0.8, thinking_mode="High")
        turn = {"route": "mutate", "confidence": 1, "timeline": "fixed"}
        reply = {"message": "A watch on glass.", "proposal": {"summary": "Silent watch", "operations": [
            {"op": "update_project", "fields": {"task_types": ["t2va"], "complete_silence": True}},
            {"op": "update_shot", "shot_id": "shot-1", "fields": {
                "steps": [{"type": "action", "text": "The watch slowly turns."}]}}]}}
        malformed = copy.deepcopy(reply)
        malformed["proposal"]["operations"][0]["replace"] = True
        answers = [turn, malformed, reply, {"issues": []}]
        with patch("video.director.generate_chat", side_effect=list(map(json.dumps, answers))) as model:
            result = director_chat(data)
        self.assertEqual(result["validation_metrics"]["correction_attempts"], 1)
        self.assertEqual(model.call_count, 4)
        retry = model.call_args_list[2].args[0]
        self.assertEqual(retry["thinking_mode"], "Low")
        self.assertEqual(retry["max_response_tokens"], 1800)
        for setting in ("temperature", "thinking_mode", "max_response_tokens"):
            self.assertEqual(retry["_llamacpp_generation_overrides"][setting], retry[setting])
        self.assertEqual(data["thinking_mode"], "High")
        preview = preview_changeset(data["document"], result["proposal"])
        self.assertIn("overall_soundscape: N/A", preview["compiled_prompt"])
        with self.assertRaises(ValueError):
            _task_types(["invented"])

    def test_spoken_delivery_does_not_duplicate_punctuation_or_coerce_corrupt_literals(self):
        event, = _dialogue_additions([{"speaker": "The narrator", "text": "Last train.",
                                       "performance": "spoken", "voiceover": True, "delivery": "softly."}])
        self.assertEqual(event["performance"], "speech")
        self.assertTrue(event["offscreen"])
        prompt = compile_prompt({"shots": [{"steps": [{"type": "dialogue", **event}]}]})
        self.assertIn("softly: <d>[English] Last train.</d>", prompt)
        for literal in (None, {}, ["lost"], "x" * 8001):
            with self.assertRaises(ValueError):
                _dialogue_additions([{"text": literal}])

    def test_sung_line_keeps_lyrics_separate_from_delivery_and_nearby_speech(self):
        data = payload('She sings exactly "Hold the light." while strumming. He replies "Yes."')
        first = {"type": "dialogue", "text": "Hold the light.", "performance": "speech",
                 "delivery": "while strumming throughout the lyric"}
        second = {"type": "dialogue", "text": "Yes.", "performance": "speech"}
        original = {"operations": [{"op": "update_shot", "fields": {"steps": [first, second]}}]}
        result = _canonicalize_requested_dialogue_literals(original, data)
        fields = result["operations"][0]["fields"]
        self.assertEqual([event["performance"] for event in fields["steps"]], ["singing", "speech"])
        self.assertEqual(first["performance"], "speech")
        _validate_requested_exact_literals({"shots": [fields]}, data)
        self.assertIn("sings while strumming throughout the lyric: <d>[English] Hold the light.</d>", compile_prompt({"shots": [fields]}))
        with self.assertRaisesRegex(ValueError, "performance"):
            _validate_requested_exact_literals({"shots": [{"steps": [first, second]}]}, data)
        fields["steps"][0]["delivery"] = "Sung with a steady tone."
        self.assertIn("sings with a steady tone: <d>[English] Hold the light.</d>", compile_prompt({"shots": [fields]}))
        self.assertEqual(_requested_performances('Do not sing "Stop." The sign says "Open".'), [])
