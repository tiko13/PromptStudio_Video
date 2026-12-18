---
{"id":"video.workflows","topic":"workflows","studio":"video","summary":"Select video workflows and distinguish diffusion models from the shared assistant LLM."}
---
Project: {project_kind}; workflow: {workflow}. Select Video workflow in the top bar. Generate applies inputs to a cached graph; Refresh [PSV] workflows reloads saved edits. On touch layouts, Tools holds Refresh, Install and Make default workflow. A structured_extension uses its source workflow. Workflows choose generation models; Video has no Image Model sidebar.
Manage the Director's shared assistant LLM in Image Studio's sidebar gear (Prompt Studio settings) > Backend settings. This does not change the video-generation model.
Choices persist per project, even when unavailable. Make default workflow sets the browser default for new/reset projects and missing choices on refresh; new projects otherwise inherit the current choice. Existing choices take priority. Switching updates references and summary without removing saved references.
Image/Video switches studios. Generate queues video beside status. A green bar totals multiple samplers up to the next Choice or output.
Provider switches wait for LLM work, stop managed Llama.cpp or unload Studio Ollama models even with Keep models loaded. External servers stay running. Cleanup failure keeps the old provider.
Connections, models and profiles persist across switches/reloads, including unavailable choices. Reasoning, output or confirmed processing renew inactivity timeout. Cancel and token/context limits apply.
Bundled workflows have generation settings but no example scenes/media. Define the production in Director before generating.
With no compatible workflow, confirm Fast, Balanced and Full quality, then review the files and download size before installing. Install workflows also offers Original Normal and Turbo, sparse, TaoMate and FastH3. Existing workflows and replays are preserved.
Global settings uses compact sections. Image output preferences are shared with Image Studio; forced image-save nodes show an override notice.
