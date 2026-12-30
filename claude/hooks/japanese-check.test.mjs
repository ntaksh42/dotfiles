// 実行: node --test claude/hooks/japanese-check.test.mjs
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { decide, isMultilineCommit, loadedSkill, needsSkill } from './japanese-check.mjs'

const user = text => JSON.stringify({ type: 'user', message: { role: 'user', content: [{ type: 'text', text }] } })
const skillCall = name => JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', name: 'Skill', input: { skill: name } }] } })
const slash = name => JSON.stringify({ type: 'user', message: { role: 'user', content: `<command-message>${name}</command-message>\n<command-name>/${name}</command-name>` } })

const writeMd = { tool_name: 'Write', tool_input: { file_path: 'E:/x/README.md', content: '# 見出し\n\n説明を書きます。' } }

test('日本語の .md への Write は、未読なら止める', () => {
  assert.equal(decide(writeMd, user('README を書いて')).hookSpecificOutput.permissionDecision, 'deny')
})

test('Skill で読み込んだ後と /japanese の後は通す', () => {
  assert.equal(decide(writeMd, [user('書いて'), skillCall('japanese')].join('\n')), undefined)
  assert.equal(decide(writeMd, [user('書いて'), skillCall('dotfiles:japanese')].join('\n')), undefined)
  assert.equal(decide(writeMd, slash('japanese')), undefined)
})

test('別のスキルを読んでいても止める', () => {
  assert.ok(decide(writeMd, skillCall('visual-explain')))
  assert.equal(loadedSkill([user('japanese を使って')]), false)
})

test('対象外のファイルや英語だけの文章は通す', () => {
  assert.equal(needsSkill('Write', { file_path: 'a.ts', content: '// 日本語のコメント' }), false)
  assert.equal(needsSkill('Write', { file_path: 'sheet.html', content: '<p>報告です</p>' }), false)
  assert.equal(needsSkill('Write', { file_path: 'a.md', content: '# English only' }), false)
  // 漢字だけ（中国語や固有名詞）は日本語の文章とみなさない
  assert.equal(needsSkill('Write', { file_path: 'a.md', content: '中文' }), false)
})

test('Edit と MultiEdit は書き足す側を見る', () => {
  assert.equal(needsSkill('Edit', { file_path: 'docs/a.md', old_string: 'x', new_string: '追記します' }), true)
  assert.equal(needsSkill('Edit', { file_path: 'docs/a.md', old_string: '削除します', new_string: '' }), false)
  assert.equal(needsSkill('MultiEdit', { file_path: 'a.txt', edits: [{ new_string: 'a' }, { new_string: 'メモ' }] }), true)
})

test('PR・Issue の本文と複数行のコミットメッセージは止め、1 行のコミットは通す', () => {
  assert.equal(needsSkill('Bash', { command: 'gh pr create --title "修正" --body "変更点です"' }), true)
  assert.equal(needsSkill('PowerShell', { command: 'az repos pr create --description "説明です"' }), true)
  assert.equal(needsSkill('Bash', { command: 'git commit -m "fix: 直す" -m "理由を書きます"' }), true)
  assert.equal(needsSkill('Bash', { command: 'git commit -m "$(cat <<\'EOF\'\nfix: 直す\n\n理由です\nEOF\n)"' }), true)
  assert.equal(needsSkill('Bash', { command: 'git commit -m "fix: 直す"' }), false)
  assert.equal(needsSkill('Bash', { command: 'gh pr view 1  # 確認する' }), false)
})

test('1 行のコミットは、トレーラーや後ろのコマンドがあっても通す', () => {
  const trailer = 'Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>'
  for (const command of [
    `git commit -qm "fix: 直す\n\n${trailer}" && git log --oneline -1`,
    `git commit -q -m "直す" -m "${trailer}"; git status -sb`,
    `git add -A && git commit -q -F - <<'EOF'\n直す\n\nCloses #915\n${trailer}\nEOF\ngit log -1`,
    `git commit -m "$(cat <<'EOF'\n直す\n\n${trailer}\nEOF\n)"`,
    `git commit -m @'\n直す\n\n${trailer}\n'@`,
    'git commit -qm "直す"\ngit status --short',
    'git commit -m "直す" && git tag -a v1 -m "リリースする"',
    'git commit -m "直す" a && git commit -m "足す" b',
  ]) assert.equal(needsSkill('Bash', { command }), false, command)
})

test('トレーラーのほかに本文があるコミットは止める', () => {
  const trailer = 'Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>'
  for (const command of [
    `git commit -qm "直す\n\n理由を書きます\n\n${trailer}"`,
    `git commit -q -F - <<'EOF'\n直す\n\n理由です\n${trailer}\nEOF`,
    `git commit -m @'\n直す\n\n理由です\n'@`,
    'git commit -m "review-check: 差分を書く\n\n理由を書きます"',
    'git commit -m "直す\n\nFixes #12 の原因を説明します"',
    `cat <<'EOF' | git commit -F -\n直す\n\n理由です\nEOF`,
    `git commit -m "直す" && git commit -F - <<'EOF'\n足す\n\n理由です\nEOF`,
    `git commit -m "$(cat <<'EOF'\n直す\n\n理由です\nEOF\n)"`,
    'git commit -m 直す -m 理由を書きます',
    "git commit -m $'直す\n\n理由です'",
    "git commit -F - <<< '直す\n\n理由です'",
    "# don't push yet\ngit commit -m '直す\n\n理由です'",
    "git commit -m 'it'\\''s' -m '理由です'",
    'git commit -m "直す" `\n  -m "理由を書きます"',
    'git commit -m "直す `"x`"\n\n理由です"',
  ]) assert.equal(needsSkill('Bash', { command }), true, command)
})

test('スクリプトの中に git commit と書いてあるだけなら通す', () => {
  assert.equal(needsSkill('Bash', { command: "cat > /tmp/a.mjs <<'E'\nif (/git commit/.test(c)) n++\n// 数える\nE\nnode /tmp/a.mjs" }), false)
})

test('isMultilineCommit は git commit より前の改行を数えない', () => {
  assert.equal(isMultilineCommit('cd x\ngit commit -m "a"'), false)
})

test('サブエージェント・無効化・transcript なしは通す', () => {
  assert.equal(decide({ ...writeMd, agent_id: 'a1' }, ''), undefined)
  assert.equal(decide(writeMd, undefined), undefined)
  process.env.JAPANESE_CHECK = 'off'
  try {
    assert.equal(decide(writeMd, ''), undefined)
  } finally {
    delete process.env.JAPANESE_CHECK
  }
})

test('シェルから文書へ書き込むときも止める', () => {
  const bash = command => needsSkill('Bash', { command })
  const pwsh = command => needsSkill('PowerShell', { command })
  assert.equal(bash("cat > docs/a.md <<'EOF'\n説明です\nEOF"), true)
  assert.equal(bash('echo "追記します" >> "my docs/a.md"'), true)
  assert.equal(bash('D=docs; echo "追記します" | tee -a "$D/a.md"'), true)
  assert.equal(bash("python - <<'EOF'\nfrom pathlib import Path\nPath('SKILL.md').write_text('説明です')\nEOF"), true)
  assert.equal(bash("sed -i 's/旧い/あたらしい/' README.md"), true)
  assert.equal(pwsh("@'\n説明です\n'@ | Set-Content -Encoding utf8 -Path README.md"), true)
  assert.equal(pwsh("Set-Content README.md 'せつめい'"), true)
  assert.equal(pwsh('Set-Content -Value "こんにちは 世界" -Path docs\\a.md'), true)
})

test('シェルの読み取り、一時フォルダ、本文の中の矢印や引用は通す', () => {
  const bash = command => needsSkill('Bash', { command })
  assert.equal(bash('grep -n "です" README.md > /dev/null'), false)
  assert.equal(bash("S=\"C:/Users/x/AppData/Local/Temp/y\"; cat > \"$S/a.md\" <<'EOF'\n説明です\nEOF"), false)
  assert.equal(bash("cd C:/Users/x/scratchpad; cat > a.md <<'EOF'\n説明です\nEOF"), false)
  assert.equal(bash("python new-sheet.py - <<'EOF'\n# 直す -> README.md\n> README.md を直します\nEOF"), false)
  assert.equal(bash("cat > a.test.mjs <<'EOF'\nwriteFileSync('a.md', 'メモ')\nEOF"), false)
  assert.equal(bash("python - <<'EOF'\nprint(open('README.md').read().count('です'))\nEOF"), false)
  assert.equal(needsSkill('PowerShell', { command: '"メモです" | Out-File "$env:TEMP\\draft.md"' }), false)
  assert.equal(bash("rg 'テスト' src > results.txt"), false)
  assert.equal(bash('cat > docs/a.md <<EOF\nEnglish only\nEOF'), false)
})
