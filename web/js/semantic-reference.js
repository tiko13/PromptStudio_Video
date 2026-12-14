import { requestSemanticReference } from "/extensions/ComfyUI_PromptStudio/js/prompt-studio/generation/semantic-reference.js";

// MiniMax subjects can represent a garment or prop, not only a person's identity.
export const VIDEO_SEMANTIC_ROLES = Object.freeze({
  subject: "A specific person, garment or object; use the instruction to limit the borrowed attributes",
  scene: "Only the setting, spatial arrangement and lighting", style: "Only the visual rendering treatment",
  action: "An action or interaction, limited to motion cues actually visible in this still", pose: "Static body or object pose",
  camera: "Camera / composition", storyboard: "Storyboard",
  first_frame: "The complete opening frame, only when explicitly requested",
  last_frame: "The complete ending frame, only when explicitly requested",
});

export function inputImage(path) {
  const parts = String(path || "").replaceAll("\\", "/").split("/");
  return {filename: parts.pop(), subfolder: parts.join("/"), type: "input"};
}

// The shared semantic interpreter has a 16k character envelope. Keep complete
// shot records and their IDs instead of slicing through JSON or quoted speech.
function assignmentContext(document) {
  const context = {
    description: String(document.main_description || "").slice(0, 3000),
    subjects: [], shots: [], totalShots: document.shots?.length || 0,
  };
  for (const [items, target] of [
    [document.subject_definitions || [], context.subjects],
    [(document.shots || []).map(({id, subjects, composition, environment, steps}) => ({
      id, subjects, composition, environment,
      actions: (steps || []).filter(step => step.type === "action").map(step => step.text),
    })), context.shots],
  ]) {
    for (const entry of items) {
      target.push(entry);
      if (JSON.stringify(context).length > 16000) { target.pop(); break; }
    }
  }
  return JSON.stringify(context);
}

export async function assignDirectorReference(fetchApi, attachment, userText, document, connection, signal) {
  const frames = (document.references || []).filter(item => item.kind === "image" && item.roles?.includes("first_frame"));
  const source = frames.length === 1 ? inputImage(frames[0].path) : null;
  try {
    const assignment = await requestSemanticReference(fetchApi, {...connection, user_text: userText,
      source_image: source, attachments: [inputImage(attachment.path)], supported_roles: VIDEO_SEMANTIC_ROLES,
      context: assignmentContext(document),
    }, signal);
    return {...attachment, usage: assignment.role, semanticInstruction: assignment.instruction};
  } catch (error) {
    if (error.semanticStatus === "discuss") return {...attachment, usage: "describe"};
    throw error;
  }
}
