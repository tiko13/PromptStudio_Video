---
{"id":"video.lora-studio-queue","topic":"video-workflows","studio":"video","summary":"Video generation queues while a LoRA Studio comparison uses ComfyUI."}
---

While LoRA Studio compares checkpoints, the status reads Generating in LoRA studio and Generate becomes Queue generation (or Queue extension). Queued video work starts after the comparison finishes or stops. Existing ComfyUI images and videos finish before a comparison begins. A disconnected comparison releases its reservation automatically after any submitted image finishes. The comparison and its images remain in LoRA Studio.

During LoRA training, Generate offers three choices. Pause training and generate waits for the next scheduled checkpoint. LoRA Studio resumes that run after ComfyUI finishes. Queue generation after training completes waits for the run to finish. Cancel leaves training alone. Keep the submitting tab open while waiting.
