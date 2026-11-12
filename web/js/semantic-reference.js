import { requestSemanticReference } from "/extensions/ComfyUI_PromptStudio/js/prompt-studio/generation/semantic-reference.js";

// MiniMax subjects can represent a garment or prop, not only a person's identity.
export const VIDEO_SEMANTIC_ROLES = Object.freeze({
  subject: "A specific person, garment or object; use the instruction to limit the borrowed attributes",
  scene: "Scene / environment", style: "Visual style", pose: "Pose",
  camera: "Camera / composition", storyboard: "Storyboard",
  first_frame: "The complete opening frame, only when explicitly requested",
  last_frame: "The complete ending frame, only when explicitly requested",
});

export function inputImage(path) {
  const parts = String(path || "").replaceAll("\\", "/").split("/");
  return {filename: parts.pop(), subfolder: parts.join("/"), type: "input"};
}

export async function assignDirectorReference(fetchApi, attachment, userText, document, connection, signal) {
  const frames = (document.references || []).filter(item => item.kind === "image" && item.roles?.includes("first_frame"));
  const source = frames.length === 1 ? inputImage(frames[0].path) : null;
  try {
    const assignment = await requestSemanticReference(fetchApi, {...connection, user_text: userText,
      source_image: source, attachments: [inputImage(attachment.path)], supported_roles: VIDEO_SEMANTIC_ROLES,
      context: JSON.stringify({description: document.main_description, shots: document.shots,
        subjects: document.subject_definitions}).slice(0, 16000),
    }, signal);
    return {...attachment, usage: assignment.role, semanticInstruction: assignment.instruction};
  } catch (error) {
    if (error.semanticStatus === "discuss") return {...attachment, usage: "describe"};
    throw error;
  }
}
