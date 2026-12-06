import assert from 'node:assert/strict'
import test from 'node:test'
import { decideAgy } from './agy-check.mjs'

const base = {
  conversationId: 'root',
  rootConversationId: 'root',
  transcriptPath: 'C:\\Users\\Example\\.gemini\\antigravity-cli\\brain\\root\\.system_generated\\logs\\transcript_full.jsonl',
}
const stop = { ...base, hookEventName: 'Stop', fullyIdle: true, terminationReason: 'NO_TOOL_CALL' }
const preTool = { ...base, hookEventName: 'PreToolUse' }
const prompt = { type: 'USER_INPUT', source: 'USER_EXPLICIT' }
const reply = content => ({ type: 'PLANNER_RESPONSE', status: 'DONE', content })
const call = (name, args, status = 'DONE') => [
  { ...reply(), tool_calls: [{ name, args }] },
  { type: 'GENERIC', status },
]
const trace = (...steps) => steps.map((step, step_index) =>
  JSON.stringify({ step_index, ...step })).join('\n')

test('agy injects the reply guidance only on the first invocation of the root CLI turn', () => {
  const input = { ...base, hookEventName: 'PreInvocation', invocationNum: 0 }
  assert.match(decideAgy(input).injectSteps[0].systemMessage.systemMessage, /\[reply-check\]/)
  assert.deepEqual(decideAgy({ ...input, invocationNum: 1 }), {})
  assert.deepEqual(decideAgy({ ...input, conversationId: 'child' }), {})
  assert.deepEqual(decideAgy({ ...input,
    transcriptPath: base.transcriptPath.replace('antigravity-cli', 'antigravity') }), {})
})

test('agy denies Japanese document writes until the skill has been read successfully', () => {
  const input = { ...preTool, toolCall: { name: 'write_file', args: { Path: 'note.md', Content: 'こんにちは' } } }
  const skill = { Path: 'C:\\Users\\Example\\.agents\\skills\\japanese\\SKILL.md' }
  assert.match(decideAgy(input, trace(prompt)).reason, /japanese/)
  assert.equal(decideAgy(input, trace(prompt, ...call('read_file', skill, 'ERROR'))).decision, 'deny')
  assert.deepEqual(decideAgy(input, trace(prompt, ...call('read_file', skill), prompt)), { decision: 'allow' })
  assert.deepEqual(decideAgy(input, undefined), { decision: 'allow' })
  assert.deepEqual(decideAgy(input, 'torn record'), { decision: 'allow' })
})

test('agy handles native edits with replacement text and ignores source code writes', () => {
  const args = { TargetFile: 'note.md', ReplacementChunks: [{ TargetContent: 'old', ReplacementContent: 'こんにちは' }] }
  assert.equal(decideAgy({ ...preTool, toolCall: { name: 'multi_replace_file_content', args } }, trace(prompt)).decision, 'deny')
  const toolCall = { name: 'write_file', args: { Path: 'source.ts', Content: '// こんにちは' } }
  assert.equal(decideAgy({ ...preTool, toolCall }, trace(prompt)).decision, 'allow')
})

test('agy continues once for a long final reply, and accepts a report written this turn', () => {
  const longReply = reply(Array.from({ length: 12 }, () => '- item').join('\n'))
  const transcript = trace(prompt, longReply)
  assert.match(decideAgy(stop, transcript).reason, /visual-explain/)
  assert.deepEqual(decideAgy({ ...stop, continuationActive: true }, transcript), {})
  assert.deepEqual(decideAgy({ ...stop, executionNum: 1 }, transcript), {})
  assert.deepEqual(decideAgy({ ...stop, fullyIdle: false }, transcript), {})
  assert.deepEqual(decideAgy(stop, trace(prompt, ...call('write_file', { Path: 'report.html' }), longReply)), {})
})

test('agy checks completion claims against edits and verification within the current turn', () => {
  const edit = call('write_file', { Path: 'source.ts', Content: 'export {}' })
  const done = reply('Done.')
  const result = decideAgy(stop, trace(prompt, ...edit, done))
  assert.equal(result.decision, 'continue')
  assert.match(result.reason, /verify-before-done/)
  assert.deepEqual(decideAgy(stop, trace(prompt, ...edit, prompt, done)), {})
  assert.deepEqual(decideAgy(stop, trace(prompt, ...edit, ...call('run_command', { CommandLine: 'npm test' }), done)), {})
  assert.deepEqual(decideAgy(stop, trace(prompt, ...call('write_file', { Path: 'source.ts' }, 'ERROR'), done)), {})
})
