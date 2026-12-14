// Editor-only helpers. The document compiler owns all H3 prompt syntax.
export const cameraLooks = [
  ['Hold', 'Static Shot', 'default', 'default'],
  ['Slow push', 'Push In', 'small', 'slow'],
  ['Reveal', 'Pull Out', 'large', 'slow'],
  ['Follow', 'Tracking Shot', 'default', 'default'],
  ['Orbit', 'Arc Shot', 'large', 'slow'],
  ['Whip pan', 'Pan Right', 'large', 'fast'],
];

export const looks = [
  ['Cinema', 'Live-action, cinematic'],
  ['Product', 'Live-action studio product photography, crisp reflections and a seamless backdrop'],
  ['Paper craft', 'Stop-motion animation with layered cut paper, visible folds and soft cast shadows'],
  ['Clay', 'Claymation with hand-shaped miniature sets and visible fingerprints'],
  ['Ink', 'Hand-drawn 2D animation with fine ink contours and translucent watercolor washes'],
  ['Vintage', 'Vintage 16 mm film with muted colors, fine grain and soft highlights'],
];

export function modeHint(mode, index, count) {
  if (mode === 'fl2va' && count === 1) return 'Describe the motion connecting the first and last frames.';
  if (!index && ['fl2va', 'i2va'].includes(mode)) return 'Start with the first movement out of the opening image.';
  if (index === count - 1 && ['fl2va', 'l2va'].includes(mode)) return 'Describe how the action settles into the final image.';
  if (mode === 'ref2va') return 'Name the reference and describe what to keep or change.';
  return 'Describe what moves, what changes and how the subject reacts.';
}

export function voices(shots, draft) {
  const cast = new Map();
  for (const shot of shots) {
    for (const step of (shot.id === draft.id ? draft : shot).steps || []) {
      if (step.type !== 'dialogue' || !step.speaker || !step.speaker_id) continue;
      const {speaker_id, speaker, language} = step;
      if (!cast.has(speaker_id)) cast.set(speaker_id, {speaker_id, speaker, language});
    }
  }
  return [...cast.values()];
}

export function hasLegacyCues(shot) {
  return [...shot.steps || [], ...shot.sound_cues || []].some(item => item.start != null || item.end != null);
}

export function useListOrder(shot) {
  for (const item of [...shot.steps || [], ...shot.sound_cues || []]) {
    delete item.start;
    delete item.end;
    delete item.timing_explicit;
  }
}

// Suggestions never modify authored words and never block the backend validation.
export function checkStory(document, mode, tokens) {
  const issues = [];
  const cast = new Map();
  const used = new Set();
  const add = (message, shot) => issues.push({message, shotId: shot?.id});
  if (document.prompt_override?.trim()) add('Manual prompt active. Open Prompt to review or revert it before using shot edits.');
  if (mode === 'fl2va' && document.shots.length > 1) add('For a continuous first-to-last transition, consider using a single shot.');
  if (document.duration_seconds > 15) add('Long clip. Consider rendering a shorter take and extending it.');
  for (const shot of document.shots) {
    const steps = shot.steps || [];
    if (!steps.some(step => step.text?.trim()) && !shot.subjects?.trim() && !shot.environment?.trim()) {
      add('Describe a subject or an action.', shot);
    }
    if (hasLegacyCues(shot)) add('Saved timing hints can change the order. Choose Use list order in the editor to clear them.', shot);
    const action = steps.filter(s => s.type === 'action').map(s => s.text).join(' ');
    const camera = shot.camera || {};
    if (camera.type === 'Static Shot' && (['small','large'].includes(camera.amplitude)
      || ['fast','slow'].includes(camera.speed) || /\bcamera\s+(?:slowly\s+)?(?:pans|tilts|zooms|pushes|tracks|pulls|moves)\b/i.test(action))) {
      add('Static camera conflicts with movement. Check Camera and the action text.', shot);
    }
    if (document.complete_silence && (steps.some(s => s.type === 'dialogue') || shot.sounds?.length || shot.audio_clips?.length)) {
      add('Complete silence is on. Check dialogue, sounds and mixed audio.', shot);
    }
    for (const step of steps.filter(s => s.type === 'dialogue')) {
      if (!step.text?.trim()) add('A dialogue or lyric line is empty.', shot);
      if (cast.has(step.speaker_id) && cast.get(step.speaker_id) !== step.speaker) {
        add(`Check ${step.speaker_id} — the speaker description changes.`, shot);
      }
      cast.set(step.speaker_id, step.speaker);
    }
    // Quoted dialogue and visible text are literal, never reference slots.
    for (const text of [action, shot.subjects, shot.composition, shot.environment, shot.lighting, camera.target, ...shot.sounds || []]) {
      for (const [token] of String(text || '').matchAll(/<(?:Picture|Audio|Video) \d+>/gi)) {
        const key = token.toLowerCase();
        if (!used.has(key) && !tokens.some(t => t.toLowerCase() === key)) add(`${token} has no matching media. Check reference order.`, shot);
        used.add(key);
      }
    }
  }
  return issues;
}
