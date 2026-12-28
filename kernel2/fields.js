'use strict';
// The fields that each object in a provider's message can hold (decision 0103). The kernel
// would pass over any other, and a misspelt field can say something that the project's
// status needs. So a message that holds one is refused.
//
// An object is named by the place where it stands: `intent.index.intents[].owner` is the
// owner of any intent in an answer to `intent.index`. An object that isn't in this list holds
// data, such as the `config` of a check, and its names are the provider's own. Only the
// `reach` of a final isn't here although its fields are fixed: `isReach` in vocabulary.js
// judges it whole. tools/check_repo.py compares the list with the protocol's schemas.

const FIELDS = {
  'manifest': ['protocol', 'name', 'version', 'capabilities', 'tools', 'trusted_base'],
  'manifest.capabilities[]': ['capability', 'granularity', 'text_files', 'determinism', 'platform_independent', 'max_reproducibility', 'comparable_summary', 'strength'],
  'manifest.capabilities[].strength': ['class', 'rank'],
  'manifest.tools[]': ['name', 'constraint', 'in_project'],
  'definition.index': ['definitions', 'rejected'],
  'definition.index.definitions[]': ['name', 'identity', 'depends_on', 'granularity', 'files'],
  'definition.index.rejected[]': ['path', 'code', 'detail'],
  'obligation.enumerate': ['obligations', 'rejected'],
  'obligation.enumerate.obligations[]': ['name', 'kind', 'specified_by', 'targets', 'mapping', 'expect', 'defect_of', 'config', 'inputs'],
  'obligation.enumerate.rejected[]': ['name', 'code', 'detail'],
  'intent.index': ['intents', 'amendments', 'rejected'],
  'intent.index.intents[]': ['name', 'file', 'statement', 'text', 'owner', 'worker', 'criteria', 'children', 'touches'],
  'intent.index.intents[].owner': ['id', 'kind'],
  'intent.index.intents[].worker': ['id', 'kind'],
  'intent.index.intents[].criteria[]': ['id', 'statement', 'gate', 'links', 'condition', 'limit_days', 'not_applicable', 'unmatched', 'scopes'],
  'intent.index.intents[].criteria[].links[]': ['binding', 'obligation', 'varying', 'patterns'],
  'intent.index.intents[].criteria[].links[].varying': ['runs', 'agree'],
  'intent.index.amendments[]': ['name', 'intent', 'changes', 'reason', 'granted_by', 'ticket'],
  'intent.index.amendments[].changes[]': ['what', 'from', 'to'],
  'intent.index.rejected[]': ['path', 'code', 'detail'],
  'next': ['program', 'args', 'inputs', 'outputs', 'limits', 'platform', 'tools', 'env', 'cwd'],
  'next.program': ['tool', 'path'],
  'next.inputs[]': ['path', 'identity', 'name'],
  'next.outputs[]': ['path', 'optional', 'directory'],
  'next.limits': ['wall_ms', 'memory_bytes', 'output_bytes'],
  'next.platform': ['os', 'arch', 'libc', 'emulated_on'],
  'next.tools[]': ['name', 'digest'],
  'final': ['verdict', 'reason', 'trusted_base', 'summary', 'attachments', 'strength', 'reach'],
  'final.attachments[]': ['path', 'identity', 'name'],
  'final.strength': ['class', 'rank'],
};
// Where a provider may add a field of its own, whose name starts with `x-`.
const EXTENSIBLE = ['manifest', 'manifest.capabilities[]', 'manifest.tools[]'];

// The first field in `value` that the protocol doesn't name, in words that say where it
// stands, or null. `place` names the object in the list, `where` the one in this message.
function unknownField(place, value, where = place) {
  if (value === null || typeof value !== 'object') return null;
  if (!Array.isArray(value) && !Object.hasOwn(FIELDS, place)) return null;
  for (const [name, inside] of Object.entries(value)) {
    let found;
    if (Array.isArray(value)) found = unknownField(`${place}[]`, inside, `${where}[${name}]`);
    else if (FIELDS[place].includes(name)) found = unknownField(`${place}.${name}`, inside, `${where}.${name}`);
    else if (name.startsWith('x-') && EXTENSIBLE.includes(place)) found = null;
    else found = `${where} holds \`${name}\`, a field that the protocol does not name`;
    if (found !== null) return found;
  }
  return null;
}

module.exports = { unknownField, FIELDS, EXTENSIBLE };
