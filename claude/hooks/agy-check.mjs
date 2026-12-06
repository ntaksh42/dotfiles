import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { decide as checkReply, remind } from './reply-check.mjs'
import { decide as checkVerification } from './verify-check.mjs'
import { decide as checkJapanese } from './japanese-check.mjs'
import { parseTranscript } from './transcript.mjs'

const cliTranscript = /(?:^|[\\/])\.gemini[\\/]antigravity-cli[\\/]brain[\\/]/i
const skillFile = /(?:^|[\\/])([\w-]+)[\\/]SKILL\.md$/i
const shellSkillRead = /\b(?:Get-Content|cat|type|head|more|bat)\b[^\r\n;|]*?[\\/]([\w-]+)[\\/]SKILL\.md\b/ig

function adaptTool(call) {
  const args = call?.args ?? {}
  const file_path = args.Path ?? args.TargetFile ?? args.FilePath
  switch (call?.name) {
    case 'write_file':
    case 'write_to_file':
      return { name: 'Write', input: { file_path, content: args.Content ?? args.CodeContent } }
    case 'edit_file':
    case 'sed_file':
    case 'replace_file_content':
      return { name: 'Edit', input: { file_path, new_string: args.NewContent ?? args.ReplacementContent ?? args.NewString } }
    case 'multi_replace_file_content':
      return {
        name: 'MultiEdit',
        input: {
          file_path,
          edits: Array.isArray(args.ReplacementChunks)
            ? args.ReplacementChunks.map(edit => ({ new_string: edit?.ReplacementContent }))
            : [],
        },
      }
    case 'notebook_edit':
      return { name: 'NotebookEdit', input: {} }
    case 'run_command':
      return { name: 'Bash', input: { command: args.CommandLine ?? args.Command } }
    case 'read_file':
    case 'view_file': {
      const match = skillFile.exec(String(args.Path ?? args.AbsolutePath ?? args.FilePath ?? ''))
      if (match) return { name: 'Skill', input: { skill: match[1].toLowerCase() } }
      break
    }
  }
}

function adaptTranscript(text) {
  if (text === undefined) return {}
  // agy records tool proposals on planner steps, followed by their execution steps.
  // Use completed executions so a denied write or an unreadable skill does not count.
  const steps = parseTranscript(text.split('\n')).filter(step => Number.isInteger(step?.step_index))
  if (!steps.length) return {}
  const byIndex = new Map(steps.map(step => [step.step_index, step]))
  const entries = []
  let lastMessage
  for (const step of steps) {
    if (step.type === 'USER_INPUT' && step.source === 'USER_EXPLICIT') {
      entries.push({ type: 'user', message: { content: 'user input' } })
      lastMessage = undefined
    }
    if (step.type !== 'PLANNER_RESPONSE' || step.status !== 'DONE') continue
    if (!step.tool_calls?.length && typeof step.content === 'string') lastMessage = step.content
    if (!Array.isArray(step.tool_calls)) continue
    const tools = step.tool_calls.flatMap((call, offset) => {
      const outcome = byIndex.get(step.step_index + offset + 1)
      if (outcome?.status !== 'DONE' || ['PLANNER_RESPONSE', 'USER_INPUT'].includes(outcome.type)) return []
      const tool = adaptTool(call)
      if (!tool) return []
      const result = [{ type: 'tool_use', ...tool }]
      if (tool.name === 'Bash') {
        for (const match of String(tool.input.command ?? '').matchAll(shellSkillRead)) {
          result.push({ type: 'tool_use', name: 'Skill', input: { skill: match[1].toLowerCase() } })
        }
      }
      return result
    })
    if (tools.length) entries.push({ type: 'assistant', message: { content: tools } })
  }
  return { transcript: entries.map(entry => JSON.stringify(entry)).join('\n'), lastMessage }
}

export function decideAgy(input, transcriptText) {
  const allowed = input.hookEventName === 'PreToolUse' ? { decision: 'allow' } : {}
  // The global hooks file is shared with the App and IDE. Only handle CLI sessions.
  if (!cliTranscript.test(input.transcriptPath ?? '')) return allowed
  if (input.rootConversationId && input.rootConversationId !== input.conversationId) return allowed

  if (input.hookEventName === 'PreInvocation' && input.invocationNum === 0) {
    const context = remind({})?.hookSpecificOutput.additionalContext
    return context ? { injectSteps: [{ systemMessage: { systemMessage: context } }] } : allowed
  }
  if (input.hookEventName === 'PreToolUse') {
    const tool = adaptTool(input.toolCall)
    if (!tool) return allowed
    const { transcript } = adaptTranscript(transcriptText)
    const result = checkJapanese({ tool_name: tool.name, tool_input: tool.input }, transcript)
    if (!result) return allowed
    return {
      decision: 'deny',
      reason: result.hookSpecificOutput.permissionDecisionReason.replace(
        'Skill ツールで japanese を読み込んでください',
        'japanese の SKILL.md (~/.claude/skills/japanese/SKILL.md) を開いてください'),
    }
  }
  if (input.hookEventName === 'Stop' && input.fullyIdle && !input.continuationActive && !input.executionNum &&
      ['NO_TOOL_CALL', 'TERMINAL_STEP_TYPE'].includes(input.terminationReason)) {
    const { transcript, lastMessage } = adaptTranscript(transcriptText)
    const request = { last_assistant_message: lastMessage }
    const reasons = [
      checkReply(request, transcript)?.reason.replace('visual-explain を呼び', 'visual-explain (~/.claude/skills/visual-explain/SKILL.md) を読み'),
      checkVerification(request, transcript)?.reason.replace(
        'Skill ツールで verify-before-done', 'verify-before-done (~/.claude/skills/verify-before-done/SKILL.md)'),
    ].filter(Boolean)
    if (reasons.length) return { decision: 'continue', reason: reasons.join('\n') }
  }
  return allowed
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  let output = {}
  try {
    const input = JSON.parse(readFileSync(0, 'utf8'))
    let transcript
    if (['PreToolUse', 'Stop'].includes(input.hookEventName) && cliTranscript.test(input.transcriptPath ?? '')) {
      try {
        transcript = readFileSync(input.transcriptPath, 'utf8')
      } catch {
        // The CLI may not have created the transcript yet.
      }
    }
    output = decideAgy(input, transcript)
  } catch {
    // A malformed hook payload must not interrupt the CLI.
  }
  process.stdout.write(JSON.stringify(output))
}
