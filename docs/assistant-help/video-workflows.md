---
{"id":"video.workflows","topic":"workflows","studio":"video","summary":"Select video workflows and distinguish diffusion models from the shared assistant LLM."}
---
Project: {project_kind}; workflow: {workflow}. Select Video workflow in the top bar. Generate applies inputs to a cached graph; Refresh [PSV] workflows reloads saved edits. On touch layouts, Tools holds Refresh, Install and Make default workflow. A structured_extension uses its source workflow. Workflows choose generation models; Video has no Image Model sidebar.
Manage the Director's shared assistant LLM in Image Studio's sidebar gear (Prompt Studio settings) > Backend settings. This does not change the video-generation model.
Choices persist per project, even when unavailable. Make default workflow sets the browser default for new/reset projects and missing choices on refresh; new projects otherwise inherit the current choice. Existing choices take priority. Switching updates references and summary without removing saved references.
Image/Video in the header switches studios. Generate at bottom right queues video; status is to its left.
Switching the shared provider waits for Studio LLM work, stops managed Llama.cpp, or unloads Ollama models used by either studio. External servers stay running. This applies with Keep models loaded; cleanup failure retains the previous provider.
Connections, models and profiles survive studio switches/reloads, including unavailable selections. Inactivity timeout renews during reasoning/output or confirmed server processing. Cancel and token/context limits still apply.
Bundled workflows have generation settings but no example scenes/media. Define the production in Director before generating.
Install workflows offers Fast, Balanced, Full quality and optional sparse, TaoMate and FastH3 experiments. Review download size before installing; user workflows and replays are preserved. Sampling Profile help covers policy, mode restrictions and wiring.
Global settings uses compact sections. Image output preferences are shared with Image Studio; forced image-save nodes show an override notice.
