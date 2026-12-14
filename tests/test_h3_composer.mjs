import test from 'node:test';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
import {checkStory, voices, useListOrder, hasLegacyCues, modeHint} from '../web/js/h3-composer.js';

test('legacy hints are optional and clearing them preserves literal content and exact audio', () => {
  const shot = {steps:[{text:'Wait, <Picture 5>!',start:0,end:1,timing_explicit:true}], sound_cues:[{text:'wind',start:.5,end:1}],
    audio_clips:[{start:.33,end:.76,gain_db:2}]};
  assert.ok(hasLegacyCues(shot));
  useListOrder(shot);
  assert.equal(hasLegacyCues(shot),false);
  assert.deepEqual(shot, {steps:[{text:'Wait, <Picture 5>!'}],sound_cues:[{text:'wind'}],audio_clips:[{start:.33,end:.76,gain_db:2}]});
});

test('cast takes live draft identities without copying dialogue, delivery or time', () => {
  const line = {speaker:'Mara',speaker_id:'S1',language:'Slovak',type:'dialogue',text:'Čau!',delivery:'softly',start:1};
  const shots=[{id:'one',steps:[line]},{id:'two',steps:[line]}];
  const draft={id:'two',steps:[{...line,speaker:'Jon',speaker_id:'S2'}]};
  assert.deepEqual(voices(shots,draft),[{speaker:'Mara',speaker_id:'S1',language:'Slovak'},{speaker:'Jon',speaker_id:'S2',language:'Slovak'}]);
});

test('mode guidance and non-mutating conflict checks distinguish literal words from references', () => {
  const doc={complete_silence:true,shots:[{id:'s',camera:{type:'Static Shot'},steps:[
    {type:'dialogue',speaker_id:'S1',speaker:'Bob',text:'<Picture 9>!'},
    {type:'action',text:'The camera pans to <Picture 1> and <Video 2>.'}
  ]}]};
  const snapshot=structuredClone(doc);
  const issues=checkStory(doc,'ref2va',['<Picture 1>']);
  assert.deepEqual(issues.map(x=>x.shotId),['s','s','s']);
  assert.match(issues[2].message,/<Video 2>/);
  assert.deepEqual(doc,snapshot);
  assert.match(modeHint('fl2va',0,1),/first and last/);
  assert.match(modeHint('l2va',1,2),/final image/);
});

const studio = readFileSync(new URL('../web/js/promptstudio_video_studio.js', import.meta.url), 'utf8');
const director = runInNewContext([
  studio.slice(studio.indexOf('const DIRECTOR_MAX_IMAGES'), studio.indexOf('const CONTINUATION_CONTEXT_FRAMES')),
  studio.slice(studio.indexOf('function directorAttachmentMetadata'), studio.indexOf('\n}', studio.indexOf('function cacheDirectorVisionObservations')) + 2),
  studio.slice(studio.indexOf('function boundedDirectorMessages'), studio.indexOf('\n}', studio.indexOf('function boundedDirectorMessages')) + 2),
  '({directorRequestAttachments,cacheDirectorVisionObservations,boundedDirectorMessages})',
].join('\n'));

test('no repeat vision pass for a successfully grounded empty frame or timeline guide', () => {
  const ref = {id:'image',kind:'image',path:'image.png',roles:['first_frame']};
  const guide = {id:'guide',kind:'image',path:'guide.png',roles:['timeline_guide']};
  const action = {id:'action',kind:'image',path:'gesture.png',roles:['action']};
  const project = {document:{references:[ref,guide,action]}};
  const attachments = director.directorRequestAttachments(project, []);
  assert.equal(attachments.length, 2);
  assert.equal(attachments[1].usage, 'action');
  const facts = {index:1, attachment_id:attachments[0].id,usage:'first_frame',observations:'An empty white frame.',subject_candidates:[]};
  const cache = value => director.cacheDirectorVisionObservations(project, attachments, [value]);
  assert.equal(cache({...facts,attachment_id:'wrong'}),false);
  assert.equal(cache({...facts,usage:'subject'}),false);
  ref.path = 'replacement.png';
  assert.equal(cache(facts),false);
  ref.path = 'image.png';
  ref.roles = ['scene'];
  assert.equal(cache(facts),false);
  ref.roles = ['first_frame'];
  assert.equal(cache(facts),true);
  assert.equal(cache(facts),false);
  assert.equal(director.directorRequestAttachments(project, []).length,1);
});

test('long Director history retains complete recent turns without clipping current instruction', () => {
  const messages = Array.from({length:50}, (_,i) => ({role:i%2?'assistant':'user',text:'turn '+i}));
  messages.push({role:'user',text:'a'.repeat(16000)+' final beat'});
  const recent = director.boundedDirectorMessages(messages, 64000);
  assert.equal(recent.length,39);
  assert.equal(recent[0].content,'turn 12');
  assert.equal(recent.at(-1).content,messages.at(-1).text);
  assert.equal(director.boundedDirectorMessages(messages,4000).length,1);
});
