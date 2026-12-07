'use strict';

/**
 * Opt-in supervisor for an ALREADY-INSTALLED local backend.
 *
 * This does not install anything. If — and only if — the user has configured a
 * `localStartCommand`, the desktop app runs that command to start a backend they
 * provisioned themselves (e.g. `docker compose up`, a venv uvicorn, a packaged
 * launcher). Dependencies such as Postgres, Redis, FFmpeg, Ollama and ComfyUI
 * remain the user's responsibility. When no command is configured, local mode
 * simply connects to an already-running backend at localBaseUrl.
 *
 * The command is run through the OS shell without a TTY, with a fixed cwd, and
 * is stopped on quit if `localStopOnQuit` is set. It is never elevated.
 */

const { spawn } = require('child_process');

class LocalBackendSupervisor {
  constructor({ spawnImpl = spawn, logger = console } = {}) {
    this.spawnImpl = spawnImpl;
    this.logger = logger;
    this.child = null;
    this.lastError = null;
  }

  get running() {
    return this.child !== null && this.child.exitCode === null && !this.child.killed;
  }

  /**
   * Start the configured command. Returns { started, reason }.
   * A blank command is a no-op success (connect to an existing backend).
   */
  start(command, { cwd, env } = {}) {
    if (!command || typeof command !== 'string' || command.trim() === '') {
      return { started: false, reason: 'No local start command configured; using an existing backend.' };
    }
    if (this.running) {
      return { started: false, reason: 'Local backend process already running.' };
    }
    try {
      this.child = this.spawnImpl(command, {
        cwd: cwd || process.cwd(),
        env: { ...process.env, ...(env || {}) },
        shell: true,
        windowsHide: true,
        stdio: 'ignore',
        detached: false,
      });
      this.child.on('error', (error) => {
        this.lastError = error.message;
        this.logger.error?.('[local-backend] spawn error:', error.message);
      });
      this.child.on('exit', (code) => {
        this.logger.info?.(`[local-backend] exited with code ${code}`);
        this.child = null;
      });
      return { started: true, reason: 'Local backend start command launched.' };
    } catch (error) {
      this.lastError = error.message;
      return { started: false, reason: `Failed to launch local backend: ${error.message}` };
    }
  }

  /** Stop the child process tree if we started one. */
  stop() {
    if (!this.child) return;
    const pid = this.child.pid;
    try {
      if (process.platform === 'win32' && pid) {
        // Kill the whole tree so a shell-wrapped command does not orphan children.
        spawn('taskkill', ['/pid', String(pid), '/t', '/f'], { windowsHide: true, stdio: 'ignore' });
      } else {
        this.child.kill('SIGTERM');
      }
    } catch (error) {
      this.logger.error?.('[local-backend] stop error:', error.message);
    } finally {
      this.child = null;
    }
  }
}

module.exports = { LocalBackendSupervisor };
