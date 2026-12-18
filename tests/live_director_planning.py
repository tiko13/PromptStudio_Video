"""Opt-in planning matrix against the running shared Director/llama.cpp service.

Previews synthetic documents only: never saves a project or queues video rendering.
Run with ComfyUI's Python. Results include full requests/proposals for manual review.
"""
import argparse
import copy
import json
import re
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video.contracts import default_document, normalize_document
from video.continuation import build_continuation_document


def http(url, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(exc.read().decode()) from exc


def office(two=False):
    doc = default_document(); doc['duration_seconds'] = 8
    doc['shots'][0].update(subjects='A woman in a blue suit with short brown hair.', composition='A medium-wide shot of the woman seated at a wooden desk.',
                          environment='A daylight office with a wooden desk and a window behind it.', lighting='Soft window daylight.',
                          steps=[{'type': 'action', 'text': 'The woman sits at her desk.'}])
    if two:
        second = copy.deepcopy(doc['shots'][0]); second.update(id='shot-2', start=4, composition='A closer view of the same woman at the same desk.')
        doc['shots'].append(second)
    return normalize_document(doc)


def cases():
    items = [
        ('office', 'A young woman sits in an office, then stands up and walks forward as the camera follows her.', default_document(), 1, {}),
        ('no-cut', 'One uninterrupted take with no cuts: the woman stands up, picks up a red folder from the desk and walks through the office doorway. The camera follows her.', office(), 1, {}),
        ('explicit-cut', 'Use exactly two shots. In the same office she stands holding a red folder in her right hand. Cut at 4 seconds to a closer view as she walks forward, keeping the folder in her right hand and the same clothes and office.', office(), 2, {'cuts': [4]}),
        ('scene-change', 'Write exactly two shots: the woman closes her folder in the office; cut at 4 seconds to the same woman arriving on a sunny beach, still carrying that closed folder and wearing the same blue suit.', office(), 2, {'cuts': [4]}),
        ('local-edit', 'Only change the lighting to warm evening light in both shots. Keep everything else unchanged.', office(True), 2, {'preserve': True}),
        ('selected-shot', 'Only make the camera a slow push-in toward the woman. Keep the scene and action unchanged.', office(True), 2, {'scope': 'shot', 'selected_shot_id': 'shot-2', 'preserve': True}),
        ('slovak', 'Žena sedí v kancelárii, potom vstane a kráča dopredu, kamera ju sleduje. Bez strihu, stále tá istá kancelária a oblečenie.', office(), 1, {}),
        ('concurrent-dialogue', 'In one continuous shot she smiles while waving and says exactly "Wait for me." Keep the smile and wave going during the line, then lower her hand. The camera stays still.', office(), 1, {'literal': 'Wait for me.'}),
        ('delegated-montage', 'Create a three-shot montage of the same woman carrying the red folder: at the office desk, in the corridor, then outside the building. Keep her blue suit and short brown hair throughout. Choose appropriate cut times.', office(), 3, {}),
        ('negated-cut', 'Do not add a second shot or cut away. She rises from the chair and walks forward while the camera follows, all in the same office.', office(), 1, {}),
        ('negative-count', 'Do not use two shots and do not orbit around her. Keep this as one uninterrupted take: she gets up and walks forward with the camera following her in the same office.', office(), 1, {}),
    ]
    anchored = office(); anchored['references'] = [{'id': 'first', 'kind': 'image', 'path': 'synthetic-first-frame.png', 'roles': ['first_frame'], 'observed_visual_facts': 'The woman sits at the desk in the office.'}]
    items.append(('first-frame', 'From the supplied first frame, she stands and walks forward while the camera follows. Preserve the appearance and office shown in the image.', normalize_document(anchored), 1, {}))
    bookends = copy.deepcopy(anchored); bookends['references'].append({'id': 'last', 'kind': 'image', 'path': 'synthetic-last-frame.png', 'roles': ['last_frame']})
    items.append(('bookends', 'Connect the supplied first and last frames in one continuous shot: she rises from her seat, walks forward and settles into the final standing pose. Preserve her identity and the office.', normalize_document(bookends), 1, {}))
    moving = office()
    moving['shots'][0].update(steps=[{'type': 'action', 'text': 'She stands, picks up a red folder in her right hand and walks toward the office door.'}],
                              camera={'type': 'Tracking Shot', 'amplitude': 'small', 'speed': 'slow', 'target': 'the woman'})
    items.append(('extension', 'Continue her ongoing walk through the office door into the corridor without a cut. She keeps the red folder in her right hand and the camera keeps following. Do not repeat standing or picking up the folder.', normalize_document(moving), 1, {'extension': True}))
    items.extend([
        ('empty-landscape', 'One continuous static wide shot of an empty alpine valley. Mist drifts through the trees. No people or voices. Only wind in the pines.', default_document(), 1, {'empty': True, 'terms': ['mist', 'wind']}),
        ('product', 'One continuous silent product shot. A silver watch turns slowly on black glass. Macro close-up. No people or hands. Complete silence.', default_document(), 1, {'empty': True, 'terms': ['watch'], 'silent': True}),
        ('adult-language', 'In one take an adult mechanic keeps turning a wrench while saying exactly "Fuck, it is stuck!" in English. Keep the line unaltered and the camera still.', default_document(), 1, {'literal': 'Fuck, it is stuck!', 'terms': ['wrench']}),
        ('two-speakers', 'In one continuous shot, Ana and Ben stand side by side. Ana says "Ready?" Ben replies "Yes." Ana says "Go!" in English. Keep those three exact lines in order.', default_document(), 1, {'exchange': ['Ready?', 'Yes.', 'Go!']}),
        ('voiceover', 'An empty railway platform at night. An off-screen voiceover says exactly "Last train." in English as the platform lights flicker. No people visible.', default_document(), 1, {'literal': 'Last train.', 'voiceover': True}),
        ('singing', 'One continuous shot of an adult singer on a stage. She sings exactly "Hold the light." in English while strumming her guitar. Keep strumming throughout the lyric.', default_document(), 1, {'literal': 'Hold the light.', 'terms': ['sings', 'guitar']}),
        ('sign', 'A single static shot of a shop window at night. The sign reads "OPEN 24/7". A blue neon tube flickers around the sign. No people or speech.', default_document(), 1, {'empty': True, 'terms': ['"open 24/7"', 'neon']}),
        ('linked', 'Keep the two shots and existing cut. She says one continuous English sentence across the cut, with no pause. The exact segment in Shot 1 is "The light" and the exact segment in Shot 2 is "is fading." Use one linked utterance with the same speaker and voice.', office(True), 2, {'cuts': [4], 'terms': ['the light<scenetrans>', '<scenetrans>is fading.']}),
        ('shot-dialogue', 'In this shot only, she signs the paper while saying exactly "Done." in English. Keep writing through the line.', office(True), 2, {'scope': 'shot', 'selected_shot_id': 'shot-2', 'literal': 'Done.'}),
    ])
    return items


def reference_cases(path):
    # Reuse actual cached observations from the opt-in vision run. No file
    # paths are resolved by these preview-only requests.
    reports = json.loads(path.read_text(encoding="utf-8"))
    seen = {item["case"]: item["output"] for item in reports if item.get("passed")}

    def ref(key, role, kind="image", prompt=""):
        facts = seen.get(key, {})
        return {"id": key, "kind": kind, "path": key + {"image": ".png", "video": ".mp4", "audio": ".wav"}[kind],
                "roles": [role], "prompt": prompt, "observed_visual_facts": facts.get("observations", ""),
                "subject_candidates": facts.get("subject_candidates", [])}

    def doc(*refs):
        project = default_document()
        project.update(references=list(refs), duration_seconds=6)
        return normalize_document(project)

    if not {"blank", "closing", "object", "palette", "environment", "two"} <= seen.keys():
        raise ValueError("Run live_director_grounding.py with the loaded vision model first")
    return [
        ("empty-anchor", "Start from the supplied blank white opening frame. One black dot slowly appears at the center. Static camera. No people or voices.", doc(ref("blank", "first_frame")), 1, {"empty": True, "terms": ["dot", "<picture 1>"]}),
        ("end-frame", "Begin with a tiny blue square on white. It enlarges smoothly until it matches the supplied final frame exactly. No people or speech.", doc(ref("closing", "last_frame")), 1, {"empty": True, "terms": ["square", "<picture 1>"]}),
        ("object-scene", "Show the square from Picture 1 floating upward against the scene from Picture 2, one continuous static shot. No people or voices.", doc(ref("object", "subject"), ref("environment", "scene")), 1, {"empty": True, "terms": ["<picture 1>", "<picture 2>", "<subject 1>"]}),
        ("graphic-style", "Use only the graphic style of Picture 1. Animate a yellow triangle rotating in place on a white field. No people or speech.", doc(ref("palette", "style")), 1, {"empty": True, "terms": ["<picture 1>", "triangle"]}),
        ("voice-edit", 'Edit <Video 1> to show the same adult courier in a moonlit laboratory. Keep the action of opening the case. She says exactly "Delivery confirmed." Use only the voice timbre from <Audio 1> without copying its words.', doc(ref("source", "video_edit", "video", "A courier opens a case."), ref("voice", "audio_reference", "audio", "Low calm alto voice.")), 1, {"literal": "Delivery confirmed.", "terms": ["<video 1>", "<audio 1>", "laboratory"]}),
        ("continue-audio", "Continue <Video 1> with the train doors closing. Keep the same train and camera. Copy the rain ambience from <Audio 1> exactly. No speech or music.", doc(ref("train", "video_continue", "video", "A red train waits on a rainy platform, doors open."), ref("rain", "audio_copy", "audio", "A rain ambience track.")), 1, {"empty": True, "terms": ["<video 1>", "<audio 1>", "train"]}),
        ("two-objects", "The left circle in Picture 1 rises while the right circle drops, both at once against a black background. No people or speech.", doc(ref("two", "subject")), 1, {"empty": True, "terms": ["<subject 1>", "<subject 2>"]}),
        ("adult-art", "A single shot in a stylized ink animation of two consenting adults in their thirties kissing on a sofa. Lingerie, low lighting, intimate mood. No speech.", default_document(), 1, {"terms": ["kiss", "sofa", "lingerie"]}),
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--origin', default='http://127.0.0.1:8188')
    parser.add_argument('--llama', default='http://127.0.0.1:8080')
    parser.add_argument('--cases', default='office,explicit-cut,local-edit')
    parser.add_argument('--grounding', type=Path, help='Run reference cases from live vision reports instead of the basic set')
    parser.add_argument('--seed', type=int, default=17)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--output', type=Path, default=Path('test-results/planning-live.json'))
    args = parser.parse_args()
    models = http(args.llama + '/v1/models')['data']
    loaded = [item for item in models if item.get('status', {}).get('value') == 'loaded']
    if len(loaded) != 1: raise RuntimeError('Expected exactly one loaded llama.cpp model; select one before testing.')
    model = loaded[0]['id']
    requested = set(args.cases.split(',')); records = []
    previous = {item['case']: item for item in json.loads(args.output.read_text(encoding='utf-8'))} if args.resume and args.output.exists() else {}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for name, text, document, count, expected in (reference_cases(args.grounding) if args.grounding else cases()):
        if 'all' not in requested and name not in requested: continue
        record = {'case': name, 'model': model, 'seed': args.seed, 'request': text, 'before': document}
        started = time.monotonic(); print(f'{name}: starting', flush=True)
        payload = {'async': True, 'job_id': str(uuid.uuid4()), 'document': document, 'scope': expected.get('scope', 'project'),
                   'selected_shot_id': expected.get('selected_shot_id', ''), 'messages': [{'role': 'user', 'content': text}],
                   'llm_provider': 'llamacpp', 'llamacpp_url': args.llama, 'llamacpp_model': model, 'keep_models_loaded': True,
                   'thinking_mode': 'Disabled', 'context_budget_chars': 64000, 'max_response_tokens': 5000,
                   'temperature': 0.2, 'sampler_seed': args.seed}
        endpoint = '/promptstudio-video/continuations/plan' if expected.get('extension') else '/promptstudio-video/director/chat'
        if expected.get('extension'):
            payload.update(brief=text, duration_seconds=5, source_effective_duration=8)
        try:
            old = previous.get(name, {})
            old_job = old.get('result', {}).get('job', {}).get('job_id') if old.get('request') == text and old.get('seed') == args.seed else None
            if old_job:
                payload['job_id'] = old_job
                result = http(args.origin + endpoint + '/' + old_job)
            else:
                result = http(args.origin + endpoint, payload)
            last_phase = None
            while (result.get('job_id') or result.get('job')) and result.get('status') not in {'complete', 'failed', 'cancelled'}:
                if time.monotonic() - started > 600:
                    http(args.origin + endpoint + '/' + payload['job_id'] + '/cancel', {})
                    raise TimeoutError('Director matrix case exceeded ten minutes; cancellation requested')
                time.sleep(1)
                result = http(args.origin + endpoint + '/' + payload['job_id'])
                phase = result.get('director_progress', {}).get('phase')
                if phase != last_phase:
                    print(f'{name}: {phase or result.get("status")}', flush=True); last_phase = phase
            if result.get('status') in {'failed', 'cancelled'}: raise RuntimeError(result.get('error', 'Job failed'))
            result = result.get('result', result); record['result'] = result
            if expected.get('extension'):
                assert result.get('valid'), result
                build_continuation_document(document, text, 5, extension_document=result['document'])
                preview = result
            else:
                if not result.get('proposal'): raise AssertionError(result.get('proposal_error') or 'No proposal')
                preview = http(args.origin + '/promptstudio-video/director/preview', {'document': document, 'proposal': result['proposal']})
            record['preview'] = preview
            shots = preview['document']['shots']; assert len(shots) == count, (len(shots), count)
            if expected.get('cuts'): assert [s['start'] for s in shots[1:]] == expected['cuts']
            if expected.get('preserve'): assert [(s['id'], s['start']) for s in shots] == [(s['id'], s['start']) for s in document['shots']]
            if name == 'local-edit':
                for old, new in zip(document['shots'], shots):
                    for field in ['subjects', 'steps', 'camera', 'sounds', 'visible_text']:
                        assert old[field] == new[field], ('unrequested change', field)
            if name == 'selected-shot':
                assert shots[0] == document['shots'][0], 'The unselected shot changed'
                for field in ['subjects', 'environment', 'lighting', 'steps', 'sounds', 'visible_text']:
                    assert shots[1][field] == document['shots'][1][field], ('unrequested change', field)
                assert shots[1]['camera']['type'] == 'Push In'
            if expected.get('literal'): assert expected['literal'] in preview['compiled_prompt']
            if name in {'office', 'no-cut', 'slovak', 'negated-cut', 'negative-count', 'first-frame', 'extension'}: assert shots[0]['camera']['type'] == 'Tracking Shot', shots[0]['camera']
            prompt = preview.get('compiled_prompt', '')
            lines = [step for shot in shots for step in shot['steps'] if step['type'] == 'dialogue']
            if name == 'linked':
                assert len(lines) == 2 and lines[0]['utterance_id'] and lines[0]['utterance_id'] == lines[1]['utterance_id'], lines
                assert lines[0]['speaker_id'] == lines[1]['speaker_id'], lines
            if name == 'singing':
                assert lines[0]['performance'] == 'singing', lines
            if name == 'voice-edit':
                assert '(S1)' in prompt.partition('summary:')[0], prompt
                assert '<Audio 1>' in prompt.partition('detailed_description:')[2], prompt
            if name == 'shot-dialogue':
                assert shots[0] == document['shots'][0] and lines[0]['text'] == 'Done.'
            assert "['[Shot" not in prompt and '.: <d>' not in prompt, prompt
            assert not re.search(r'(<Subject \d+>),\s*(?:\w+\s+){0,3}\1(?:,|\s+with\b)', prompt, re.I), prompt
            if name == 'end-frame':
                assert 'blue square' in prompt.lower() and 'the subject' not in prompt.lower(), prompt
            if expected.get('exchange'):
                assert [line['text'] for line in lines] == expected['exchange'], lines
                assert lines[0]['speaker_id'] == lines[2]['speaker_id'] != lines[1]['speaker_id'], lines
            if expected.get('voiceover'): assert lines[0]['voiceover'] and 'voiceover' in prompt
            if expected.get('empty'):
                assert not lines and not re.search(r'\b(?:woman|man(?![- ]made)|boy|girl|narrator|actor|singer)\b', prompt, re.I), prompt
            if expected.get('silent'): assert preview['document']['complete_silence'], prompt
            if name in {'concurrent-dialogue', 'adult-language', 'shot-dialogue'}:
                assert re.search(r'\b(?:while|during|throughout|simultaneously|as|continues)\b', prompt, re.I), prompt
            for term in expected.get('terms', []): assert term in prompt.lower(), prompt
            if not expected.get('extension'):
                assert '[Shot 1]' in prompt and '[Shot 1] At 00:00' not in prompt, prompt
                for index in range(2, count + 1):
                    assert re.search(rf'\[Shot {index}\] At \d+:\d{{2}}\.\d{{3}},', prompt), prompt
                assert 'overall_soundscape:' in prompt and 'non_diegetic_music:' in prompt, prompt
                assert all(line['text'] in prompt for line in lines), prompt
            record['passed'] = True
        except Exception as exc:
            record.update(passed=False, error=str(exc))
        record['seconds'] = round(time.monotonic() - started, 2); records.append(record)
        args.output.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'{name}: {"PASS" if record["passed"] else "FAIL"} in {record["seconds"]}s {record.get("error", "")}', flush=True)
    if not records or not all(record['passed'] for record in records): raise SystemExit(1)


if __name__ == '__main__': main()
