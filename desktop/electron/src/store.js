'use strict';

/**
 * Persisted user configuration and recent-project history.
 * Writes atomically (temp file + rename) and never stores secrets: the bearer
 * session is held only in renderer memory by the web app, never here.
 */

const fs = require('fs');
const path = require('path');
const { normalizeConfig } = require('./config');

function readJsonSafe(filePath, fallback) {
  try {
    const raw = fs.readFileSync(filePath, 'utf8');
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : fallback;
  } catch {
    return fallback;
  }
}

function writeJsonAtomic(filePath, value) {
  const dir = path.dirname(filePath);
  fs.mkdirSync(dir, { recursive: true });
  const tmp = `${filePath}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(value, null, 2), { encoding: 'utf8', mode: 0o600 });
  fs.renameSync(tmp, filePath);
}

class ConfigStore {
  constructor(paths) {
    this.paths = paths;
    this.config = normalizeConfig(readJsonSafe(paths.configFile, {}));
    this.recentProjects = readJsonSafe(paths.recentProjectsFile, []);
    if (!Array.isArray(this.recentProjects)) this.recentProjects = [];
    // Persist on first run so user data exists from launch (and so an uninstall
    // leaves a real, preservable data directory behind).
    if (!fs.existsSync(paths.configFile)) {
      this.persistConfig();
    }
  }

  persistConfig() {
    writeJsonAtomic(this.paths.configFile, this.config);
  }

  get() {
    return { ...this.config };
  }

  update(patch) {
    this.config = normalizeConfig({ ...this.config, ...(patch || {}) });
    this.persistConfig();
    return this.get();
  }

  /** Record a project as recently used (most-recent-first, capped, de-duplicated). */
  addRecentProject(project) {
    if (!project || typeof project.id !== 'string' || typeof project.name !== 'string') {
      return this.listRecentProjects();
    }
    const entry = {
      id: project.id,
      name: project.name,
      backend: typeof project.backend === 'string' ? project.backend : '',
      openedAt: new Date().toISOString(),
    };
    const rest = this.recentProjects.filter((item) => item.id !== entry.id);
    this.recentProjects = [entry, ...rest].slice(0, 10);
    writeJsonAtomic(this.paths.recentProjectsFile, this.recentProjects);
    return this.listRecentProjects();
  }

  listRecentProjects() {
    return this.recentProjects.slice();
  }
}

module.exports = { ConfigStore, readJsonSafe, writeJsonAtomic };
