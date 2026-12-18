# PromptStudio_Video

Python routes live in `video/`, help cards in `docs/assistant-help/`, and private
project/workflow stores in ignored `user-data/`. Startup moves legacy root stores
without changing their contents. Shared services live in the companion's
`backend/`; see its `docs/repository-layout.md` for the complete layout.

Build MiniMax H3 videos in a visual, shot-based studio that keeps timing, references, dialogue, camera, and sound under your control.

`PromptStudio_Video` is the standalone video companion for [`ComfyUI_PromptStudio`](https://github.com/tiko13/ComfyUI_PromptStudio) and works directly with current native ComfyUI MiniMax nodes.

Saved projects use Prompt Studio's shared compressed history store. Backend startup automatically migrates the entire Image and Video libraries and retires obsolete recovery copies after verification. Current projects remain intact. Projects → History storage shows usage and dated recovery checkpoints, and can restore an individual project. The shared policy keeps recent, daily, and weekly checkpoints within a recovery budget; temporary legacy backups expire after migration. See the companion's `docs/history-storage.md` for details.

## Versioned H3 sampling and experiments

The Shots sidebar's **LoRAs & reference adapters** section loads content LoRAs
separately from Turbo sampling. **Refresh adapters** scans registered `loras`,
`refmods` and `audio_refmods` folders. Select matching H3 adapters; a filename in
the catalog does not establish FL2VA/Ref2VA compatibility. RefLoRAs have separate
model strength and visual/audio retention controls. Active reference adapters
select Ref2VA in Auto mode and require that model connection in the workflow.
Selections persist with projects and freeze into render snapshots and extensions.

The shared `KCPP_PromptStudioLoraLoader` applies model-only content weights.
`PSV_MiniMaxH3ReferenceAdapters` loads standalone RefMod v2/v4, v5 visual/audio
bundles and RefLoRA v1 containers, without another custom-node pack. It patches
the RefLoRA's model weights once and appends selected reference latents to native
conditioning. These are unnumbered references; native uploaded media keeps its
existing labels. Lower retention blends the latent toward a low-pass version.
Small files still cost attention tokens, and audio support does not promise
voice identity. Creation/training tools remain external. On the ComfyUI canvas,
choose the adapter in the new node and wire its model/positive outputs onward.

Formats: [RefMod](https://github.com/Luisacaotica/ComfyUI-MiniMaxH3Mod/blob/main/BUNDLE_FORMAT.md),
[RefLoRA](https://github.com/malcolmamal/ComfyUI-MiniMaxH3RefLoRA/blob/main/HYBRID_FORMAT.md).

**Install workflows** in the top bar installs separate Fast, Balanced and Full
quality workflows. The installer shows missing bytes, reuses verified models,
resumes downloads and preserves existing workflows and generation snapshots.
The new `PSV_MiniMaxH3SamplingProfile` couples the adapter, strength, sampler,
steps and shifts; downstream `BasicScheduler` uses `simple`.

| Profile | Base modes | REF2VA |
| --- | --- | --- |
| Fast | FL2V v1.2 768p, 4 steps, shifts 6/3 | REF2V v1.0 768p, 8 steps, shifts 12/3 |
| Balanced | FL2V v1.0 768p, 8 steps, shifts 6/3 | REF2V v1.0 768p, 8 steps, shifts 12/3 |
| Full quality | 20 steps, shifts 11/4 | 25 steps, shifts 11/4 |

Modern acceleration adapters use strength 1. Legacy Turbo profiles keep their
existing policy and weights. Newly installed bundled workflows use PyTorch
dense attention, avoiding the known int8-convrot/CK attention alignment issue.
Existing user graphs are not silently patched.

Optional experiment bundles isolate native sol-attn, TaoMate T2VA and FastH3 V2.
Sparse attention retains exact audio rows; its sigma window is calculated after
the profile's shifts. FastH3 requires its matching checkpoint and VSA at 10%
keep, 8 steps, `res_multistep/simple`, shifts 10/3, and does not support REF2VA.
Missing kernels and mismatched checkpoints fail explicitly. TaoMate is limited
to T2VA and uses native ManualSigmas with retained states 0,16,33,49 from its
shifted 50-point grid (12/3), not a generic Simple schedule. Its converted LoRA
is an experiment, not the original streaming engine.
These presets have no guaranteed local speed or quality improvement. Compare
speech, synchronization, motion, identity and artifacts before adopting one.

For controlled comparisons, queue the same document/canvas/duration/seed through
Studio using one optimization at a time. Observe each prompt ID with
`tools/observe_h3_benchmark.py --prompt-id ID --label dense --output result.json`
using the ComfyUI Python environment. Record cold runs separately from repeats.
The observer never queues or unloads models: it records runtime metadata,
execution time, cache use, output descriptors and sampled whole-device VRAM.
It rejects cached sampling as valid timing evidence; sampled VRAM can miss peaks
and includes other processes. Fill in the human quality review fields separately.

Release contracts: [FL2V 4-step v1.2](https://huggingface.co/lightx2v/Minimax-h3-Turbo/discussions/52),
[FL2V 8-step](https://huggingface.co/lightx2v/Minimax-h3-Turbo/discussions/48),
[REF2V 8-step](https://huggingface.co/lightx2v/Minimax-h3-Turbo/discussions/51),
[native FastH3](https://docs.comfy.org/tutorials/video/minimax/minimax-h3-fastvideo).

## Prompt continuity, guides and rewrite review

Give dialogue segments in adjacent shots the same **Dialogue link ID** to compile
connecting `<scenetrans>` markers and explicit audio continuity. Each segment
keeps its exact text. Speaker, language and performance must agree; a cutoff
cannot continue. Prompt preview adds advisory speech-density and camera checks.

Assign **Timed generation guide** to an image, video or audio asset and set its
guide time in Media. Timeline diamonds preview the guide; arrow keys move one
frame and Shift moves one second. Guides use native `MiniMaxH3AddGuide`, remain
separate from identity references and do not force REF2VA. Trim clips to fit the
remaining timeline. Generation guidance does not guarantee an exact frame;
exact imported audio remains a separate postprocessing feature.

**Prompt > Review specialist rewrite** evaluates pasted text or `enhanced_prompt`
JSON from LightX2V's [8B](https://huggingface.co/lightx2v/MiniMax-H3-Prompt-Rewriter-LoRA-8B)
or [Omni](https://huggingface.co/lightx2v/MiniMax-H3-Prompt-Rewriter-LoRA-Omni)
adapter. Host the specialist separately with its matching base model; the 8B
release excludes REF2VA. Keep duration, canvas and media ordering consistent.
Review compares required sections, spoken blocks, speaker IDs and visible text.
**Use as Director draft** then opens a conversion request through the existing
shared LLM service and normal proposal review. It never directly changes the
document or generation prompt, and structural checks are not a quality score.

## Compose and review a video

Start with **Story**. Write the opening action directly, choose a camera move and set the duration. Add media by role, insert its numbered token into the action, and use **Look & sound** for project style, ambience and score. The Director brief is for planning. **Checks** reviews the storyboard, reference mapping, camera, cast and audio before the server compiles the prompt.

The project timeline keeps proportional shots, draggable cuts, guides and frame-based playback. **Timing** exposes roll/ripple, display units, resize policy and rehearsal controls. MiniMax treats cut timestamps as guidance. Within a shot, drag or use arrows to order actions and dialogue. **Cast** reuses speakers across shots. Older saved ranges still influence phrasing until you choose **Use list order** and save the shot.

Open **Scene** for framing, **Camera** for movement, strength, speed and target, and **Details** for synchronized sounds and literal text. **Mix** handles imported recordings separately. Source trim, placement, gain and fades apply after rendering. H3 can cut earlier or later than the planned audio position. **Grab frame** adds a paused take's frame as project media. **Compose** returns from playback to editing, and **View takes** returns to the results.

The backend probes
the actual audio stream duration through PyAV and supports its common audio
containers and codecs, including WAV, MP3, FLAC, OGG/Opus, M4A/AAC, AIFF, and
WMA where the installed FFmpeg build provides the decoder.

<!-- Hero screenshot slot: full Video Studio with preview, timeline, and shot navigator.
Suggested file: docs/images/video-studio-timeline.png
![Video Studio timeline and shot editor](docs/images/video-studio-timeline.png)
-->

## Collaborate with two local AI Directors

Ask the **Video director** to critique or compose the whole production, or use the **Shot director** for a focused change. Both return structured proposals for review. Director edits take effect when you apply them. Assigning an image role updates the media list immediately.

The Director can use up to 40 messages within a configurable character budget. Existing saved budgets are respected. In **Local LLM and context settings**, choose **Use 64,000 characters** for the larger default. Allow additional room in your model for the H3 guide and response. Older turns drop out as whole exchanges. The current instruction must fit.

Fixed cuts skip separate shot planning. Multi-shot composition and retiming use a validated plan. The reviewer compares the requested changes against the compiled prompt. A rejected proposal stays unapplied. Each new image is grounded separately, including object-only and empty frames. A successful empty observation is reusable. For overlapping dialogue, put the action in a step and specify the ongoing gesture in delivery, with only the exact words in the speech field.

Run the opt-in local checks with the ComfyUI interpreter after loading one vision-capable llama.cpp model. The commands below use synthetic data without saving projects or rendering video.

```text
<ComfyUI-venv-python> -B tests/live_director_grounding.py
<ComfyUI-venv-python> -B tests/live_director_planning.py --cases all
<ComfyUI-venv-python> -B tests/live_director_planning.py --cases all --grounding test-results/grounding-live.json --output test-results/reference-live.json
```

<!-- Screenshot slot: Video director proposal with apply/discard review.
Suggested file: docs/images/grand-director.png
![Video director reviewing a multi-shot video](docs/images/grand-director.png)
-->

## Use every MiniMax H3 generation mode from one project

Drop in first and last frames, images, video, or audio, assign clear semantic roles, and let the project route T2VA, I2VA, FL2VA, L2VA, or REF2VA automatically. Reference labels, dialogue, lyrics, and visible text remain explicit and protected.

<!-- Screenshot slot: media library with several references and MiniMax roles.
Suggested file: docs/images/reference-modes.png
![MiniMax reference media and automatic generation modes](docs/images/reference-modes.png)
-->

## Preview exact prompts and replay exact generations

The structured project document remains authoritative while a deterministic compiler builds the guide-compliant MiniMax prompt. Every result keeps its prompt, project state, routing, and executable workflow snapshot for inspection and replay.

Completed renders also expose **Continue video**. Video Studio sends the final
39 frames and their exact 65 audio-latent steps into the target head of a new
MiniMax H3 sample. ComfyUI's native nested denoise mask protects the complete
picture prefix and the first 57 audio steps; the final eight audio steps use a
half-cosine release into the generated future. Native guides inside the protected
prefix are removed so they cannot compete with the exact target latent.

After decoding, Video Studio saves both a separately playable trimmed extension
and a private overlap-bearing assembly segment. Cumulative output uses the full
39-frame visual blend and gives the incoming segment ownership of overlap audio,
so the model's Soft AV audio release reaches the final soundtrack. Every
generation stores a compact v3 latent tail plus immutable public and assembly
lineage. Parent generations are never overwritten, so any shorter version can
still be played or branched. Generated parents reuse their sampled latent
directly; older or imported parents fall back through the audiovisual VAEs. No
third-party motion-context node pack or ComfyUI runtime patch is required.

The continuation dialog offers two paths. **Quick generate** sends one concise
free-form development directly into a single continuation shot. **Build full
extension** creates a durable extension project linked to the immutable source
render and workflow snapshot. The extension uses the normal timeline and Shot
Editor, so it may contain multiple cuts, ordered action and verbatim dialogue
steps, camera changes, visible text, generated sound cues, ambience, and music.
Full planning runs as a background job with progress, cancellation, retry and an
explicit **Apply extension plan** step. Applying a plan creates one child project and
preserves the parent; a failed or cancelled plan is not silently applied. The
same provider scheduler used by Image and the Video Directors owns planning.
Its authored timeline describes only the new 5–15 second tail; Video Studio
injects the 39-frame Soft AV handoff, offsets authored cuts and first-shot event timing,
then removes the overlap automatically. **Shot director** works on every
extension shot and receives a read-only description of the source's final shot
so Shot 1 continues rather than replaying the boundary. Video director and new
media references are intentionally disabled in structured extensions for now.

Every completed, failed, interrupted, or cancelled continuation also exposes
**Regenerate extension**. It queues only a new tail from the same immutable parent handoff;
the original video and earlier accepted segments are not sampled again. Quick
extensions may revise their free-form development and duration in the dialog,
while structured extensions use the project's current authored shots. A fresh
seed is used, the replacement is assembled against the same saved source
segments, and the previous variation remains available for comparison.

<!-- Screenshot slot: compiled prompt preview beside generation history and replay.
Suggested file: docs/images/prompt-preview-and-replay.png
![Deterministic prompt preview and video replay history](docs/images/prompt-preview-and-replay.png)
-->

## Move seamlessly from still image to video

With the companion image extension installed, send a Prompt Studio result straight into the active video project and assign it as a frame or reference without exporting and re-importing it manually.

<!-- Screenshot slot: imported Prompt Studio image in the Video Studio media library.
Suggested file: docs/images/image-studio-handoff.png
![Prompt Studio image received by Video Studio](docs/images/image-studio-handoff.png)
-->

This repository is under active development. The sections below cover requirements, the Director document, AI behavior, workflows, integration, and development details.

## Requirements

- The companion `ComfyUI_PromptStudio` repository, which owns shared local-LLM
  settings and Llama.cpp server management, including optional startup with
  ComfyUI and its delayed shutdown watchdog when ComfyUI exits.
- A current ComfyUI build containing the native MiniMax H3 and video nodes.
- MiniMax H3 model, text encoder, and VAE files.
- KJNodes is recommended for the optimized workflow path. It is not imported by
  the Director itself.

No additional pip package is currently required. ComfyUI supplies PyTorch,
PyAV, torchaudio, Pillow, and its native media loaders.

The installation metadata retains Python `>=3.9`. Only Python **3.14** through
the ComfyUI VENV was verified locally for this audit; Python 3.9–3.13 remain
unverified. The companion's quality workflow targets 3.14, and its
[release checklist](https://github.com/tiko13/ComfyUI_PromptStudio/blob/master/docs/release-checklist.md)
separates unit/browser-fixture evidence from native GPU and media validation.
There is no unconditional startup installer for host-provided packages.

Runtime compatibility is capability-based: the host must provide native
`MiniMaxH3ImageToVideo`, `MiniMaxH3ReferenceToVideo`, `SaveVideo`, H3 nested latent
and denoise-mask support, the required media codecs, and isolated `graphToPrompt`
conversion with serialized subgraphs. `/promptstudio-video/capabilities`
advertises `native_h3_soft_av_39`; this is the supported 39-frame continuation
contract, not proof that a model or GPU render has been exercised on that host.

The bundled workflows are maintained as readable source JSON in
[`workflows/`](workflows/). `video/default_setup.py` loads those files directly
with the standard library; there are no opaque compressed workflow strings to
regenerate. Source serialization is deterministic, and packaging tests check the
normal/Turbo node contracts and round-trip data. Keep this directory in source
and registry distribution archives.

## Installation

Install the repository as:

```text
ComfyUI/custom_nodes/PromptStudio_Video
```

Restart ComfyUI after installation.

## Current capabilities

The current vertical slice contains:

- `Prompt Studio MiniMax H3 Director`, a ComfyUI custom node;
- automatic T2VA, I2VA, FL2VA, L2VA, and REF2VA routing;
- a deterministic prompt compiler following MiniMax's official base and full-reference formats;
- native ComfyUI MiniMax conditioning and latent creation;
- lazy FL2VA/REF2VA model selection;
- first-frame, last-frame, image, video, and audio reference loading;
- ordered actions and dialogue, generated sounds and overlapping post-render audio clips per shot,
- post-render exact-audio overlay/replacement with source trimming, gain, fades, and authoritative duration probing;
- dependency-free native H3 Soft AV continuation with exact target-prefix masks, immutable parent/child lineage, separately viewable extension segments, and overlap-aware cumulative outputs;
- a transactional full-screen Director Canvas with frame-snapped shot trimming, drag-to-reorder editing, media drag-and-drop, camera direction, dialogue, visible text, sound, and media roles;
- a standalone Video Studio with durable projects, authoritative manual shot editing, a docked proportional timeline, frame-snapped trimming, per-shot editors, draggable action/dialogue steps, media roles, `[PSV]` workflow discovery, deterministic prompt preview, queueing, progress, video history, and exact workflow replay;
- context-budgeted Video director and Shot director workflows for KoboldCpp, Ollama, or Llama.cpp, with conversational advice, validated structured proposals, stale-document protection, and explicit apply/discard review; and
- a versioned capability and document API for Prompt Studio integration.

## Director document

The node stores a versioned JSON document rather than treating the compiled
prompt as its source of truth. Its references determine Auto mode:

| Reference roles | Resolved mode |
| --- | --- |
| No references | T2VA |
| One `first_frame` image | I2VA |
| One `first_frame` and one `last_frame` image | FL2VA |
| One `last_frame` image | L2VA |
| Subject/style/scene/video/audio references | REF2VA |

The final prompt is compiled at execution time. Alignment instructions use the
effective MiniMax duration after the frame count is snapped upward to the
model's `17k+5` temporal grid.

Video Studio records the native dimensions of imported images and videos and
offers each aspect ratio in the Canvas selector. First-frame, last-frame, video
editing, and video continuation roles can link the canvas to their source
geometry. The linked ratio is resized to a configurable target megapixel value
(about 1.03 MP by default, matching `768 × 1344`) and both axes are rounded to
MiniMax H3's required multiple of 32.

Each shot owns an authoritative chronological `steps` list. Action and dialogue
steps can be interleaved and are compiled in their exact top-to-bottom order;
dialogue text remains verbatim inside MiniMax `<d>` tags. Normalized documents
contain no parallel action or dialogue mirrors. Older saved documents receive
a one-way conversion to `steps` when loaded. Camera movement is stored as
motion type, amplitude, speed, and target, then compiled into natural English.

Director proposals write performance changes only through `steps`; legacy shot
sequence fields are rejected. Synchronized shot sounds remain separate
from the chronological performance sequence, while the overall soundscape and
non-diegetic music keep their guide-defined roles. **Complete silence**
suppresses dialogue, shot sounds, ambience, and music in the compiled prompt
without deleting the editable document content.

The editable **Production brief** is a planning synopsis for the user and Video
director. It is not compiled into the MiniMax prompt. The Video director uses it
to infer the useful shot count and translates its visual beats into the
timeline-specific shot fields. It is also available as **Production brief
(planning only)** in the workflow node's Director Canvas.

Reference and shot identifiers use MiniMax's guide-exact grammar:
`<Picture 1>`, `<Video 1>`, `<Audio 1>`, `<Subject 1>`, and `[Shot 1]`. Legacy
compact forms are normalized outside dialogue and visible text, which remain
verbatim.

## AI Directors

Use **Ask Video director** in the production card for whole-video critique and
on-demand multi-shot composition. The Video director receives every shot plus
the production brief, global audiovisual fields, references, and MiniMax
constraints. Approved proposals may update project-level style and sound,
reference definitions and retention analysis, revise any shot, change cut
times, or add and remove shots. Small changes are field patches that preserve
everything not mentioned. Explicit full-production or full-scene rewrites use
replacement operations: every omitted old prompt field is cleared, protected
text may be replaced as part of that reviewed rewrite, and any stale raw-prompt
override is discarded when the proposal is applied. REF2VA proposals must represent
every source reference, use every defined label in the summary and applicable
shots, and populate all six full-reference sections before generation.

Use **Shot director** in the shot popup editor for the
tighter shot-focused workflow. It receives only the selected shot and immediate
neighbors, and its proposals can update descriptive fields, sound, camera, and
append newly requested dialogue on that selected shot.

Both buttons open the local LLM consultation panel with separate conversation
histories. Prompt Studio is the source of truth for local-provider endpoints,
selected Ollama/Llama.cpp models, Llama.cpp reasoning caps, fixed-folder config-profile
selection, and managed-server configuration. Video Studio reuses those saved settings and the primary
Prompt Studio status/model-management APIs while keeping only its Director
message/context assembly and a thin adapter to those shared services here.

Before the main answer, a small zero-temperature structured LLM router classifies
the newest turn as a concrete proposal request, discussion, or clarification.
It reads bounded recent conversation, so declarative motion descriptions,
screenplay-like fragments, polite commands, corrections, and follow-ups are not
limited to a hard-coded verb list. Advice-only turns keep the normal
conversational sampling temperature. Edit requests that require a structured
proposal cap temperature at `0.2` so camera types and the document's other enums
remain stable; automatic contract correction uses `0.0`.

Exploratory questions and requests for explanation remain conversational and
do not create an Apply action. Direct edit commands, including politely worded
requests, produce a validated proposal for explicit review before anything is
changed.

The latest Director answer has the same response navigation as image Prompt
Studio: move left and right through saved alternatives, or use the right arrow
on the newest answer to regenerate the same user turn. Each alternative keeps
its own validated proposal and apply/discard state, and failed answers remain
regenerable.

The default 64,000-character context budget contains compact production data,
canonical reference labels, and up to 40 recent conversation messages. The
Video director never silently drops shots: increase the context budget if a
large production does not fit. Older chat turns are discarded first when that
budget is tight; the current instruction is never tail-truncated, because doing
so could discard a leading constraint such as "do not." If the complete current
instruction cannot fit, the request stops with a clear error. KoboldCpp's
reported token count and context length further cap the response when available.
Chat history is retained locally but approved document state is the
authoritative long-term memory.

The response-token setting defaults to `0` (automatic). KoboldCpp uses the
remaining context up to its Director safety cap, Ollama uses fill-context
generation, and Llama.cpp uses the available server context while keeping
private reasoning separate from the final answer. A positive value remains
available when a hard final-answer allowance is desired. Llama.cpp also reuses
the reasoning cap configured in Prompt Studio's active LLM profile.

Director requests run as background jobs so the browser does not mistake a
long processing operation for a failed HTTP request. Through Prompt Studio's shared
provider service, Video Studio reports live token progress when the selected
provider exposes it: KoboldCpp output is counted through its token endpoint,
while Llama.cpp reads active decoded-token counts from `/slots` and
distinguishes thinking from final response output when possible.
The request timeout defaults to 600 seconds and can be adjusted in Director
settings.

The compact toolbar status icon covers the selected local LLM and ComfyUI.
Green means all services are ready, orange means work is being processed, and
red means a service needs attention. KoboldCpp processing can be aborted via
its API; Llama.cpp cancellation closes Video Studio's active streams without
stopping the server. Start/stop/restart, file browsing, config building, and
model selection remain in the primary Prompt Studio UI.

Existing dialogue, visible text, and references remain protected in both
scopes. The Director may append newly requested dialogue but cannot rewrite or
remove an existing line or speaker ID. The Video director cannot remove a shot
containing protected dialogue or visible text. Every proposal is previewed
against a document hash, normalized, compiled, and applied only after
confirmation.

Concrete requests to create, compose, generate, revise, or apply video content
require a structured proposal. If a local model returns only prose or an invalid
change set, Video Studio makes up to three automatic correction attempts with a
larger response allowance; if those omit a valid change set, the response
reports the omission instead of implying it can be applied. If intent routing
itself fails, automatic fallback mode preserves and validates any proposal the
main Director returns rather than silently deleting it.

Up to four images may be dragged into a Director turn or selected with **Add
image**. Each attachment has an explicit usage:

- **Describe only** sends the image to the vision model for visible-detail
  extraction without adding it to MiniMax conditioning.
- First frame, last frame, subject, scene, style, pose, camera, and storyboard
  usages add the uploaded image to project references with that semantic role
  and expose its canonical `<Picture N>` token to the Director.

Each image is sent to its own short, deterministic grounding pass for the
current turn, without the requested action or the other images. The pass
extracts subject candidates, private matching aliases, and structured grounded
appearance attributes, which are cached on the project reference. Subjects in
first/last-frame anchors receive stable `<Subject N>` tokens too. Before the
larger Director call, natural identifiers are resolved to those tokens and the
private aliases and raw subject observations are removed from its context.
Subject definitions keep a concise source binding and explicitly exclude the
source picture's background, scene, lighting, composition, and camera framing.
Grounded attributes remain private unless the user explicitly requests an
appearance detail or change; they are never pasted automatically into the
compiled prompt. Older turns retain compact metadata and the Director's
textual answer, avoiding repeated vision tokens. KoboldCpp requires an active
vision model with MMProj and Jinja; Ollama must report the `vision` capability;
Llama.cpp must advertise `modalities.vision` from `/props` for the selected
model and be started with the matching MMProj file.

The compiler follows MiniMax's official guides:

- [T2VA / I2VA / FL2VA / L2VA prompt guide](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_base_en.md)
- [Full-reference prompt guide](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md)

## Minimal workflow

1. Load the MiniMax H3 FL2VA and REF2VA diffusion models.
2. Apply any desired KJ optimization to each model before connecting it.
3. Load the MiniMax CLIP, video VAE, and audio VAE.
4. Connect them to `Prompt Studio MiniMax H3 Director`.
5. Connect the selected `model`, `positive`, and `latent` outputs to the normal
   guider and sampler path.
6. Decode video and audio with their matching VAEs.
7. Use native `CreateVideo` and `SaveVideo` for output.
8. Save the workflow with a `[PSV]` filename prefix for future Video Studio
   discovery.

The Director requests only the active diffusion-model input through ComfyUI's
lazy-input mechanism.

## Separate MiniMax H3 Turbo workflow

Keep the normal full-step workflow unchanged and save Turbo wiring as a second
`[PSV]` workflow. Connect the Director's selected `model`, `mode`, `width`, and
`height` outputs to `Prompt Studio MiniMax H3 Turbo Profile`. Connect the
profile's outputs as follows:

- `model` to any ordinary content `LoraLoaderModelOnly` chain, then through
  model patches and `MiniMaxH3SigmaShift`; connect that shifted model to both
  the guider and `BasicScheduler`;
- `steps` to `BasicScheduler.steps`;
- `shift_video` and `shift_audio` to `MiniMaxH3SigmaShift`.

The `auto_quality` preset selects the FL2VA 768p four-step profile only for its
exact 1344x768 training canvas, the mixed-resolution FL2VA eight-step profile
for other base-mode canvases, and the task-specific REF2VA four-step profile
for reference generation. `fast_4step` selects the mixed-resolution FL2VA
four-step profile away from 1344x768. T2VA, I2VA, FL2VA, L2VA, and continuation
all use the FL2VA family; REF2VA uses its own LoRA.

Install the Kijai rank-reduced Turbo files under `ComfyUI/models/loras` before
queueing. The node accepts an exact relative path and can also resolve a moved
file by basename when there is only one match. Its default strength is 0.75.
Do not enable `EasyCache` or `SpectrumApplyMiniMaxH3` in the initial Turbo
workflow; their behavior on a four- or eight-step distilled schedule has not
been validated. Add content LoRAs after the Turbo Profile so they remain
independent of inference-mode routing and sampling policy.

## Capability endpoint

Prompt Studio can detect the companion at:

```text
GET /promptstudio-video/capabilities
```

The current response advertises API version 1, prompt-document version 1, the
`[PSV]` prefix, the MiniMax H3 adapter, and the standalone Video Studio page.

Open the standalone page at:

```text
http://127.0.0.1:8188/PromptStudio?mode=video
```

Video Studio discovers saved ComfyUI workflows whose filenames begin with
`[PSV]`. A compatible workflow currently needs exactly one executable
`PSV_MiniMaxH3Director` and one native `SaveVideo` output.

When Video Studio finds no compatible workflow, it offers **H3 Fast, Balanced
and Full quality**. A second confirmation lists the required files and remaining
download size. Use **Install workflows** in the top bar to choose any bundle.

| Bundle | Diffusion models and adapters | Fresh download |
|---|---|---:|
| Fast, Balanced and Full quality (default) | FL2VA and REF2VA plus FL2V 4-step v1.2, FL2V 8-step and REF2V 8-step 768p adapters | 69.31 GB |
| Original Normal and Turbo | FL2VA and REF2VA plus four resized LightX2V adapters | 64.87 GB |
| Experimental sparse attention | FL2VA and REF2VA | 63.44 GB |
| Experimental TaoMate | FL2VA plus the three-step text-to-video adapter | 42.65 GB |
| Experimental FastH3 V2 | FastH3 V2 eight-step distilled INT8 | 43.63 GB |

Each total includes the shared Qwen3-VL 32B NVFP4 AWQ encoder, FP16 video VAE
and FP32 audio VAE. Setup checks configured ComfyUI model folders, reuses
verified files and adjusts new workflows to their registered paths. Existing
workflows are preserved. Downloads resume from `.part` files and are checked
against the expected SHA-256 before installation.

Projects and cached workflow snapshots are stored transactionally in ignored
runtime files inside this repository. Every queued generation stores its
normalized document, compiled prompt, effective duration, output routing, and
complete executable workflow snapshot for exact replay.

## License

Copyright (c) 2026 tiko13.

PromptStudio Video is free software: you can redistribute it and/or modify it
under the terms of the GNU General Public License, version 3 only
(`GPL-3.0-only`). It is distributed without any warranty, including the implied
warranties of merchantability or fitness for a particular purpose.
See [LICENSE](LICENSE) for the complete terms.

Third-party dependencies and model weights retain their respective licenses.

## Development checks

Activate the ComfyUI virtual environment, then run these commands from the Video repository.

```powershell
python -B -m unittest discover -s tests -v
node --check web\js\promptstudio_video_studio.js
node --check web\js\promptstudio_video_redirect.js
git diff --check
```
