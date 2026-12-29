'use strict';
// The rules a schema cannot express, for one check (conformance/README.md, "Host
// checks"). Pure functions: each returns the reason the host's input, a manifest, a
// run description or a final is refused, or null. The rules are kept in the
// contract's order, and the first broken gives the reason.

const { checkPath } = require('./paths');
const { caselessKey } = require('./unicode');
const { identityOf } = require('./identity');
const { unknownField } = require('./fields');
const { isSortedSet } = require('./canonical');
const { isReach, isGranted, RANKS, CHECKED_UNDER, CHECKING, ROLES } = require('./vocabulary');

// The one protocol version every host's `hello` offers (conformance/README.md,
// "Session" and "Host checks"): a manifest must name it, or it is refused.
const PROTOCOL = '0.2';
const MAX_RUNS = 8;
const VERDICTS = ['passed', 'failed', 'error', 'unsupported'];
const RESTING_ON_A_RUN = ['passed', 'failed'];
const TOOL_NAME = /^[A-Za-z0-9._-]+$/;

// `${tool:NAME}` wherever it stands in an argument: every tool an argument names.
const TOOL_REFERENCE = /\$\{tool:([^}]*)\}/g;
// An argument that starts with a tool and a file in it: `${tool:NAME}/PATH`.
const TOOL_FILE_START = /^\$\{tool:[^}]*\}\/(.*)$/s;
// Each segment of PATH in `${tool:NAME}/PATH` holds ASCII letters, digits, `.`, `_` and
// `-` only (rule 5), so nothing such as `=/etc/passwd` can be carried after a tool file.
const TOOL_FILE_SEGMENT = /^[A-Za-z0-9._-]+$/;
// Characters that can start or join a path; any of them makes an argument a path.
const PATH_CHARACTERS = ['/', '\\', '~', '@', '$', '%', '..'];

function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isString(value) {
  return typeof value === 'string';
}

// A list whose every member is an object with these fields as strings.
function isListOf(value, fields) {
  return Array.isArray(value) && value.every((item) => isObject(item) && fields.every((field) => isString(item[field])));
}

// A list, or an empty one in its place. Used only after the shape has been checked,
// so that each later rule stands on its own.
function list(value) {
  return Array.isArray(value) ? value : [];
}

function objectOr(value) {
  return isObject(value) ? value : {};
}

function isStrings(value) {
  return Array.isArray(value) && value.every(isString);
}

function isArgv(value) {
  return Array.isArray(value) && value.length > 0 && value.every(isString);
}

// ASCII letters lowered, nothing else: how output and input paths are compared.
function asciiLower(text) {
  return text.replace(/[A-Z]/g, (letter) => String.fromCharCode(letter.charCodeAt(0) + 32));
}

function passesPathCheck(path) {
  return isString(path) && checkPath(Buffer.from(path, 'utf8')).accepted === true;
}

// Every file that an obligation names, in whatever role.
function namedFiles(obligation) {
  return ROLES.flatMap((role) => (Object.hasOwn(obligation, role) ? obligation[role] : []));
}

// Decision 0100, rule 2: a conformance check names at least one file that ties its two
// sides, and no other kind has such a list.
function mappingFitsTheKind(obligation) {
  const given = Object.hasOwn(obligation, 'mapping');
  if (obligation.kind !== 'conformance') return !given;
  return given && isStrings(obligation.mapping) && obligation.mapping.length > 0;
}

// What is wrong with the lists of files that an obligation names, or null (decision 0100,
// rules 3 and 4). None of them is left out any more, and each holds strings.
function faultOfLists(obligation) {
  const roles = ROLES.filter((role) => Object.hasOwn(obligation, role));
  const unsorted = roles.find((role) => !isSortedSet(obligation[role]));
  if (unsorted !== undefined) {
    const files = obligation[unsorted];
    const first = files.find((file, at) => at > 0 && !isSortedSet([files[at - 1], file]));
    return `\`${unsorted}\` is not sorted, or holds a file twice: ${first} is the first out of place`;
  }
  if (obligation.kind !== 'conformance') return null;
  const empty = roles.find((role) => obligation[role].length === 0);
  if (empty !== undefined) return `\`${empty}\` holds no file`;
  for (const [at, one] of roles.entries()) {
    for (const other of roles.slice(at + 1)) {
      const files = new Set(obligation[other]);
      const both = obligation[one].find((file) => files.has(file));
      if (both !== undefined) return `\`${one}\` and \`${other}\` both hold ${both}`;
    }
  }
  return null;
}

// The host's own input: `bad-input` unless it has the contract's shape. Nothing is filled
// in here, so an obligation holds the lists that a provider may leave out.
function inputProblem(request) {
  if (!isObject(request)) return 'bad-input';
  if (!isString(request.root) || !isArgv(request.provider) || !isArgv(request.executor)) return 'bad-input';
  if (Object.hasOwn(request, 'output_reader') && (!isArgv(request.output_reader)
    || request.output_reader.some((word) => word.includes('\u0000')))) return 'bad-input';
  const obligation = request.obligation;
  if (!isObject(obligation) || !CHECKED_UNDER.has(obligation.kind) || !isStrings(obligation.specified_by) || !isStrings(obligation.targets)) return 'bad-input';
  if (!mappingFitsTheKind(obligation) || faultOfLists(obligation) !== null) return 'bad-input';
  if (!isListOf(request.inputs, ['path', 'identity'])) return 'bad-input';
  if (!isListOf(request.tools, ['name', 'digest'])) return 'bad-input';
  // Rule 3 has every run name this platform, and rule 2 refuses a field that nobody knows.
  if (!isObject(request.platform) || unknownField('next.platform', request.platform) !== null) return 'bad-input';
  if (!Number.isSafeInteger(request.deadline_ms) || request.deadline_ms <= 0) return 'bad-input';
  return null;
}

// The manifest of a checking provider: `bad-manifest` unless it names the protocol
// version `hello` offered, has the contract's shape and holds no field that nobody knows.
function manifestProblem(manifest) {
  if (!isObject(manifest) || manifest.protocol !== PROTOCOL || !Array.isArray(manifest.capabilities)) return 'bad-manifest';
  if (unknownField('manifest', manifest) !== null) return 'bad-manifest';
  if (!manifest.capabilities.every((entry) => isObject(entry) && isString(entry.capability))) return 'bad-manifest';
  const names = manifest.capabilities.map((entry) => entry.capability);
  if (new Set(names).size !== names.length) return 'bad-manifest';
  const limited = manifest.capabilities.filter((entry) => CHECKING.includes(entry.capability) && 'strength' in entry);
  if (!limited.every(({ strength }) => isObject(strength) && isString(strength.class) && RANKS.includes(strength.rank))) return 'bad-manifest';
  if (!Array.isArray(manifest.tools) || !manifest.tools.every((tool) => isObject(tool) && isString(tool.name) && TOOL_NAME.test(tool.name)
    && (!('constraint' in tool) || isString(tool.constraint))
    && (!('in_project' in tool) || (isString(tool.in_project) && tool.in_project !== '')))) return 'bad-manifest';
  if (!isGranted(manifest.trusted_base)) return 'bad-manifest';
  return null;
}

// The strength the manifest declares for the capability under which a check is asked for, or null.
function ceilingOf(manifest, capability) {
  const entry = manifest.capabilities.find((offered) => offered.capability === capability);
  return entry !== undefined && isObject(entry.strength) ? entry.strength : null;
}

function declaredTools(manifest) {
  return new Set(manifest.tools.map((tool) => tool.name));
}

// Rule 2: the shape of a run description. `env` is left to rule 7.
function hasShape(run) {
  return isObject(run) && unknownField('next', run) === null
    && isObject(run.program) && isString(run.program.tool) && isString(run.program.path)
    && Array.isArray(run.args)
    && isListOf(run.inputs, ['path', 'identity'])
    && isListOf(run.outputs, ['path'])
    && list(run.outputs).every((output) => ['directory', 'optional']
      .every((key) => !Object.hasOwn(output, key) || typeof output[key] === 'boolean'))
    && isListOf(run.tools, ['name', 'digest'])
    && isObject(run.platform)
    && (!('cwd' in run) || isString(run.cwd))
    && (!('limits' in run) || (isObject(run.limits) && Object.values(run.limits).every(Number.isSafeInteger)));
}

// Every tool the run names: its program's, and each `${tool:NAME}` in any argument.
function toolsNamed(run) {
  const named = [objectOr(run.program).tool];
  for (const argument of list(run.args).filter(isString)) {
    for (const match of argument.matchAll(TOOL_REFERENCE)) named.push(match[1]);
  }
  return named;
}

// The PATH of every `${tool:NAME}/PATH` argument. An argument holding NUL is left to rule 10.
function toolFiles(run) {
  const files = [];
  for (const argument of list(run.args).filter(isString)) {
    if (argument.includes('\u0000')) continue;
    const file = TOOL_FILE_START.exec(argument);
    if (file !== null) files.push(file[1]);
  }
  return files;
}

// Every path rule 5 checks: the program's, each input's and output's, each file a
// `${tool:NAME}/PATH` argument places, and the starting directory.
function pathsOf(run) {
  const paths = [objectOr(run.program).path, ...list(run.inputs).map((input) => objectOr(input).path),
    ...list(run.outputs).map((output) => objectOr(output).path), ...toolFiles(run)];
  if ('cwd' in run) paths.push(run.cwd);
  return paths;
}

function holdsToolFileCharacters(file) {
  return file.split('/').every((segment) => TOOL_FILE_SEGMENT.test(segment));
}

function isFreeWord(argument) {
  if (PATH_CHARACTERS.some((characters) => argument.includes(characters))) return false;
  for (let i = 0; i < argument.length; i += 1) {
    const code = argument.charCodeAt(i);
    if (code < 0x20 || code > 0x7e) return false;
  }
  return true;
}

// Rule 6: an argument that is not a free word is, whole, one of the run's input paths
// or one file of a tool. What the PATH of a tool file may hold is rule 5's, which every
// such argument has passed by now. An argument that is not a string, or holds NUL, is
// left to rule 10.
function argumentAllowed(argument, inputs) {
  if (!isString(argument) || argument.includes('\u0000')) return true;
  return isFreeWord(argument) || inputs.includes(argument) || TOOL_FILE_START.test(argument);
}

// The check a run belongs to: what it was asked for and what it may use.
//   platform    the platform the check was asked for
//   declared    Set of tool names the manifest declares
//   given       Map of tool name to digest, the tools the check was given
//   inputs      Map of path to identity, the check's inputs
//   named       the files the obligation names, in whatever role
//   runs        how many runs the check has had so far
function runProblem(description, check) {
  if (check.runs >= MAX_RUNS) return 'too-many-runs';
  if (!hasShape(description)) return 'bad-description';
  const run = objectOr(description);
  const args = list(run.args);
  const inputs = list(run.inputs).map(objectOr);
  const outputs = list(run.outputs).map(objectOr);
  const tools = list(run.tools).map(objectOr);
  if (identityOf(run.platform === undefined ? null : run.platform) !== identityOf(check.platform)) return 'platform-mismatch';
  if (toolsNamed(run).some((name) => !check.declared.has(name))) return 'undeclared-tool';
  if (toolsNamed(run).some((name) => !check.given.has(name))) return 'tool-not-in-key';
  if (toolsNamed(run).some((name) => !tools.some((tool) => tool.name === name))) return 'tool-not-in-run';
  if (tools.some((tool) => !check.given.has(tool.name))) return 'tool-not-in-key';
  if (tools.some((tool) => check.given.get(tool.name) !== tool.digest)) return 'tool-digest-mismatch';
  if (!pathsOf(run).every(passesPathCheck)) return 'bad-path';
  if (!toolFiles(run).every(holdsToolFileCharacters)) return 'bad-path';
  const runInputs = inputs.map((input) => input.path);
  if (!args.every((argument) => argumentAllowed(argument, runInputs))) return 'bad-path';
  if ('env' in run) return 'env-not-allowed';
  const taken = new Set([...runInputs, ...check.inputs.keys()].map(asciiLower));
  if (outputs.some((output) => taken.has(asciiLower(output.path)))) return 'output-overwrites-input';
  for (const output of outputs) {
    if (output.directory !== true) continue;
    const path = caselessKey(output.path);
    if ([...runInputs, ...check.inputs.keys()].some((input) => {
      const key = caselessKey(input);
      return key === path || key.startsWith(path + '/');
    })) return 'output-overwrites-input';
  }
  if (inputs.some((input) => !check.inputs.has(input.path))) return 'input-not-in-key';
  if (inputs.some((input) => check.inputs.get(input.path) !== input.identity)) return 'identity-mismatch';
  if (!args.every((argument) => isString(argument) && !argument.includes('\u0000'))) return 'bad-arguments';
  if (!check.named.every((path) => runInputs.includes(path))) return 'missing-input';
  return null;
}

function rank(strength) {
  return isObject(strength) ? RANKS.indexOf(strength.rank) : -1;
}

// The check a final belongs to:
//   runs           how many runs exited and were passed back
//   ceiling        the strength the manifest declares for the check's capability, or null
//   isRegularFile  path to true if it names, under the root and through no symbolic
//                  link, a regular file small enough to hash
//   identityOf     path to the identity of its bytes under the root, or null
function finalProblem(final, check) {
  if (!isObject(final)) return 'bad-final';
  if (unknownField('final', final) !== null) return 'bad-final';
  if ('attachments' in final && !isListOf(final.attachments, ['path', 'identity'])) return 'bad-final';
  if ('trusted_base' in final && !isGranted(final.trusted_base)) return 'bad-final';
  if ('reach' in final && !isReach(final.reach)) return 'bad-final';
  const attachments = list(final.attachments).map(objectOr);
  if (!attachments.every((attachment) => passesPathCheck(attachment.path))) return 'bad-path';
  if (!attachments.every((attachment) => check.isRegularFile(attachment.path))) return 'bad-path';
  if (!attachments.every((attachment) => check.identityOf(attachment.path) === attachment.identity)) return 'identity-mismatch';
  if (!VERDICTS.includes(final.verdict)) return 'bad-verdict';
  if (!RESTING_ON_A_RUN.includes(final.verdict)) return null;
  if (check.runs < 1) return 'verdict-without-run';
  if (rank(final.strength) < 0 || rank(final.strength) > rank(check.ceiling)) return 'strength-above-ceiling';
  if (objectOr(final.strength).class !== objectOr(check.ceiling).class) return 'strength-class-mismatch';
  // A tool that stopped before it was done has shown nothing about the rest (decision 0080).
  if (final.verdict === 'passed' && 'reach' in final && !final.reach.finished) return 'unfinished-pass';
  return null;
}

module.exports = {
  inputProblem, manifestProblem, namedFiles, mappingFitsTheKind, faultOfLists, ceilingOf, declaredTools, runProblem, finalProblem, toolsNamed, argumentAllowed, MAX_RUNS,
};
