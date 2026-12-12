import { spawn } from 'node:child_process'
import { join } from 'node:path'

const home = process.env.USERPROFILE || process.env.HOME
const bashBin = process.env.DSH_NOTIFY_BASH || 'bash'
const notifier = join(home, '.local', 'bin', 'notify-agent-done')

export const name = 'dsh-approvals-notify'

export function apply(ctx) {
  ctx.on('approval/request', async function (request, next) {
    let reason = ''
    if (typeof request.reason === 'string' && request.reason.trim()) {
      reason = ' (' + request.reason.trim().slice(0, 120) + ')'
    }
    const tool = request.toolName || 'action'
    const message = 'Approve ' + tool + reason
    try {
      const child = spawn(bashBin, [notifier, 'DeepSeek Harness', message], {
        detached: true,
        stdio: 'ignore',
        windowsHide: true
      })
      child.on('error', function () {})
      child.unref()
    } catch (error) {
    }
    return next()
  })
}
