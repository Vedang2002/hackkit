// Data layer. Mock mode reads the local data/ folder (served from the kit root).
// API mode (?api=...) follows docs/PLAN.md §8 and is untested until those endpoints exist.
import { KINDS, VISITS } from './mock/beliefs.js';

const params = new URLSearchParams(location.search);
export const API = params.get('api');
export const VISIT = params.get('visit') || 'transcript-1';
const ROOT = '../data';

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url} answered ${r.status}`);
  return r.json();
}

// Pick the answer a field holds at a given moment: strongest kind first, then the latest.
// Mirrors PLAN v4 S6. Kinds ranked 7 never fill a field; they only explain.
export function settle(history, upToSeg = Infinity) {
  const heard = history.filter(h => h.seg <= upToSeg);
  const usable = heard.filter(h => KINDS[h.kind].rank < 7);
  if (!usable.length) return { current: null, heard };
  const current = usable.reduce((best, h) =>
    KINDS[h.kind].rank < KINDS[best.kind].rank ||
    (KINDS[h.kind].rank === KINDS[best.kind].rank && h.seg > best.seg) ? h : best);
  return { current, heard };
}

function flattenChecklist(checklist) {
  const blocks = [];
  const nameCount = {};
  checklist.blocks.forEach((b, bi) => {
    const base = b.name || `Section ${bi + 1}`;
    nameCount[base] = (nameCount[base] || 0) + 1;
    const block = { index: bi, name: base, color: b.backgroundColor, groups: [] };
    for (const seg of b.segments || []) {
      let group = { heading: null, items: [] };
      block.groups.push(group);
      for (const it of seg.items || []) {
        if (it.type === 'Title') {
          group = { heading: it.title, items: [] };
          block.groups.push(group);
        } else if (it.type !== 'Description') {
          group.items.push({ id: it.id, type: it.type, title: it.title, required: !!it.required,
            options: (it.parts || []).map(p => p.text || p.title).filter(Boolean) });
        }
      }
    }
    block.groups = block.groups.filter(g => g.items.length);
    blocks.push(block);
  });
  // Two sections share a name in Reonic's example; number the repeats.
  const seen = {};
  for (const b of blocks) if (nameCount[b.name] > 1) b.name += ` (${seen[b.name] = (seen[b.name] || 0) + 1})`;
  return blocks;
}

async function loadMock() {
  const meta = VISITS[VISIT] || { name: VISIT, roles: {}, elsewhere: [], history: {}, flags: [] };
  const [checklist, transcript, key] = await Promise.all([
    getJSON(`${ROOT}/checklist/examples/checklist.example.en.json`),
    getJSON(`${ROOT}/transcripts/${VISIT}.json`),
    getJSON(`${ROOT}/lab/answer_keys/${VISIT}.json`),
  ]);
  const segments = transcript.segments.map((s, i) => ({ i, t: s.timeSeconds, speaker: s.speaker,
    role: meta.roles[s.speaker] || s.speaker, text: s.text }));
  const items = {};
  for (const [id, k] of Object.entries(key.items)) {
    const value = k.value_text && k.value_text !== '(empty)' ? k.value_text : null;
    items[id] = { value, status: k.status, confidence: k.confidence, note: k.note,
      evidence: (k.segments || []).filter(n => segments[n]).sort((a, b) => a - b),
      history: meta.history[id] || null, locked: false };
  }
  return { mode: 'sample', title: meta.name, meetingName: transcript.meetingName,
    blocks: flattenChecklist(checklist), items, segments, elsewhere: meta.elsewhere, flags: meta.flags };
}

async function loadApi() {
  const base = API.replace(/\/$/, '');
  const [tree, gate, flags] = await Promise.all([
    getJSON(`${base}/api/visits/${VISIT}/checklist`),
    getJSON(`${base}/api/visits/${VISIT}/gate`).catch(() => null),
    getJSON(`${base}/api/visits/${VISIT}/flags`).catch(() => []),
  ]);
  // Expected shape (PLAN §8): tree like Reonic's checklist + per-item {value,status,confidence,evidence[],note,locked}.
  const items = {};
  for (const b of tree.blocks || []) for (const s of b.segments || []) for (const it of s.items || [])
    if (it.result) items[it.id] = { ...it.result, evidence: [], history: it.result.history || null };
  return { mode: 'live', title: tree.title || VISIT, blocks: flattenChecklist(tree), items,
    segments: tree.segments || [], elsewhere: [], flags: flags.flags || flags, gate };
}

export const loadVisit = () => (API ? loadApi() : loadMock());

export async function loadLab() {
  const names = ['v1-giant-prompt', 'v2-pipeline', 'try-t1'];
  const runs = await Promise.all(names.map(n => getJSON(`${ROOT}/lab/results/${n}.json`).catch(() => null)));
  return runs.filter(Boolean);
}
