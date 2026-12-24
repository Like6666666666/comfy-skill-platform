const { app, BrowserWindow, dialog, shell } = require('electron');
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const net = require('node:net');
const path = require('node:path');

const isPackaged = app.isPackaged;
const DESKTOP_ROOT = isPackaged ? process.resourcesPath : path.resolve(__dirname, '..');
const BACKEND_DIR = isPackaged
  ? path.join(process.resourcesPath, 'backend')
  : path.join(DESKTOP_ROOT, 'backend');
const FRONTEND_DIST_DIR = isPackaged
  ? path.join(process.resourcesPath, 'frontend', 'dist')
  : path.join(DESKTOP_ROOT, 'frontend', 'dist');

const DATA_DIR = path.join(app.getPath('userData'), 'data');
const WORKFLOW_DIR = path.join(DATA_DIR, 'workflows');
const UPLOAD_DIR = path.join(DATA_DIR, 'uploads');
const LOG_DIR = path.join(app.getPath('userData'), 'logs');
const SECRET_FILE = path.join(app.getPath('userData'), 'desktop-secret.json');
const BACKEND_LOG = path.join(LOG_DIR, 'backend.log');
const WORKER_LOG = path.join(LOG_DIR, 'worker.log');

let mainWindow = null;
let backendProcess = null;
let workerProcess = null;
let backendPort = null;
let backendLogStream = null;
let workerLogStream = null;
let stopping = false;

function ensureDirectories() {
  fs.mkdirSync(DATA_DIR, { recursive: true });
  fs.mkdirSync(WORKFLOW_DIR, { recursive: true });
  fs.mkdirSync(UPLOAD_DIR, { recursive: true });
  fs.mkdirSync(LOG_DIR, { recursive: true });
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}

function readOrCreateJwtSecret() {
  try {
    if (fs.existsSync(SECRET_FILE)) {
      const parsed = JSON.parse(fs.readFileSync(SECRET_FILE, 'utf8'));
      if (typeof parsed.jwt_secret === 'string' && parsed.jwt_secret.length >= 32) {
        return parsed.jwt_secret;
      }
    }
  } catch {
    // A corrupted local secret is replaced below.
  }

  const secret = crypto.randomBytes(48).toString('base64url');
  fs.writeFileSync(
    SECRET_FILE,
    JSON.stringify({ jwt_secret: secret, created_at: new Date().toISOString() }, null, 2),
    { mode: 0o600 },
  );
  return secret;
}

function resolvePythonExecutable() {
  if (process.env.DESKTOP_PYTHON) {
    return process.env.DESKTOP_PYTHON;
  }
  if (isPackaged) {
    if (process.platform === 'win32') {
      return path.join(process.resourcesPath, 'python', 'python.exe');
    }
    return path.join(process.resourcesPath, 'python', 'bin', 'python3');
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

function buildBackendEnvironment(port) {
  const sqlitePath = path.join(DATA_DIR, 'skills.db').replaceAll('\\', '/');
  const pythonPath = [BACKEND_DIR, process.env.PYTHONPATH || ''].filter(Boolean).join(path.delimiter);

  return {
    ...process.env,
    PYTHONPATH: pythonPath,
    DATABASE_URL: `sqlite:///${sqlitePath}`,
    WORKFLOW_STORAGE_DIR: WORKFLOW_DIR,
    UPLOAD_STORAGE_DIR: UPLOAD_DIR,
    FRONTEND_DIST_DIR,
    PLATFORM_JWT_SECRET: readOrCreateJwtSecret(),
    SEED_ADMIN_USERNAME: process.env.SEED_ADMIN_USERNAME || 'admin',
    // Local unsigned test build only. The password is not a vendor key and is
    // intentionally fixed for first-run convenience; change it after login.
    SEED_ADMIN_PASSWORD: process.env.SEED_ADMIN_PASSWORD || 'admin12345',
    SKILL_EXECUTOR: process.env.SKILL_EXECUTOR || 'mock',
    TOKEN_GATEWAY_MOCK: process.env.TOKEN_GATEWAY_MOCK || 'true',
    TOKEN_GATEWAY_BASE_URL: process.env.TOKEN_GATEWAY_BASE_URL || 'http://127.0.0.1:3000',
    COMFY_API_BASE_URL: process.env.COMFY_API_BASE_URL || 'http://127.0.0.1:8189',
    COMFY_ALLOW_ANONYMOUS: process.env.COMFY_ALLOW_ANONYMOUS || 'false',
    LOG_LEVEL: process.env.LOG_LEVEL || 'INFO',
    BACKEND_PORT: String(port),
    AUTO_INIT_DB: 'true',
    AUTO_SEED_ADMIN: 'true',
    DESKTOP_PARENT_PID: String(process.pid),
  };
}

function startBackend(port) {
  return new Promise((resolve, reject) => {
    const pythonExecutable = resolvePythonExecutable();
    const args = [
      '-m',
      'uvicorn',
      'app.main:app',
      '--host',
      '127.0.0.1',
      '--port',
      String(port),
    ];

    backendLogStream = fs.createWriteStream(BACKEND_LOG, { flags: 'a' });
    backendLogStream.write(
      `\n[desktop] starting backend at ${new Date().toISOString()} python=${pythonExecutable} cwd=${BACKEND_DIR}\n`,
    );

    const child = spawn(pythonExecutable, args, {
      cwd: BACKEND_DIR,
      env: buildBackendEnvironment(port),
      windowsHide: true,
      detached: process.platform !== 'win32',
    });
    backendProcess = child;

    child.stdout.on('data', (chunk) => backendLogStream.write(chunk));
    child.stderr.on('data', (chunk) => backendLogStream.write(chunk));
    child.on('error', reject);
    child.on('exit', (code, signal) => {
      backendLogStream.write(`[desktop] backend exited code=${code} signal=${signal}\n`);
      if (!stopping && code !== 0) {
        reject(new Error(`Backend process exited with code ${code}.`));
      }
    });

    resolve();
  });
}

function startWorker() {
  const pythonExecutable = resolvePythonExecutable();
  const args = ['-m', 'app.skills.worker_main'];

  workerLogStream = fs.createWriteStream(WORKER_LOG, { flags: 'a' });
  workerLogStream.write(
    `\n[desktop] starting worker at ${new Date().toISOString()} python=${pythonExecutable} cwd=${BACKEND_DIR}\n`,
  );

  const child = spawn(pythonExecutable, args, {
    cwd: BACKEND_DIR,
    env: buildBackendEnvironment(backendPort),
    windowsHide: true,
    detached: process.platform !== 'win32',
  });
  workerProcess = child;

  child.stdout.on('data', (chunk) => workerLogStream.write(chunk));
  child.stderr.on('data', (chunk) => workerLogStream.write(chunk));
  child.on('error', (error) => {
    workerLogStream.write(`[desktop] worker spawn error: ${error.message}\n`);
  });
  child.on('exit', (code, signal) => {
    workerLogStream.write(`[desktop] worker exited code=${code} signal=${signal}\n`);
  });
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitForHealth(port, timeoutMs = 60_000) {
  const deadline = Date.now() + timeoutMs;
  let lastError = 'unknown error';

  while (Date.now() < deadline) {
    try {
      await new Promise((resolve, reject) => {
        const request = http.get(
          { host: '127.0.0.1', port, path: '/health', timeout: 1500 },
          (response) => {
            response.resume();
            if (response.statusCode === 200) {
              resolve();
            } else {
              reject(new Error(`HTTP ${response.statusCode}`));
            }
          },
        );
        request.on('error', reject);
        request.on('timeout', () => {
          request.destroy(new Error('health request timeout'));
        });
      });
      return;
    } catch (error) {
      lastError = error?.message || String(error);
      await sleep(500);
    }
  }

  throw new Error(`Backend health check failed: ${lastError}`);
}

function terminateChild(child) {
  if (!child) {
    return Promise.resolve();
  }

  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) {
        return;
      }
      settled = true;
      clearTimeout(forceTimer);
      child.removeListener('exit', finish);
      resolve();
    };

    child.once('exit', finish);
    const forceTimer = setTimeout(() => {
      try {
        if (process.platform === 'win32') {
          spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true });
        } else {
          try {
            process.kill(-child.pid, 'SIGKILL');
          } catch {
            child.kill('SIGKILL');
          }
        }
      } catch {
        // The process may already have exited.
      }
      setTimeout(finish, 500);
    }, 2000);

    try {
      if (process.platform === 'win32') {
        child.kill();
      } else {
        try {
          process.kill(-child.pid, 'SIGTERM');
        } catch {
          child.kill('SIGTERM');
        }
      }
    } catch {
      // The process may already have exited.
    }
  });
}

async function stopBackend() {
  if (stopping) {
    return;
  }
  stopping = true;
  const children = [backendProcess, workerProcess].filter(Boolean);
  backendProcess = null;
  workerProcess = null;
  await Promise.all(children.map(terminateChild));
}

function createMainWindow(port) {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1200,
    minHeight: 760,
    title: 'ComfySkill Platform',
    backgroundColor: '#f6f7fb',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.loadURL(`http://127.0.0.1:${port}`);

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('http://') || url.startsWith('https://')) {
      shell.openExternal(url);
    }
    return { action: 'deny' };
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

async function startApplication() {
  ensureDirectories();
  backendPort = await findFreePort();

  try {
    await startBackend(backendPort);
    await waitForHealth(backendPort);
    startWorker();
    createMainWindow(backendPort);
  } catch (error) {
    dialog.showErrorBox(
      'ComfySkill 启动失败',
      `${error?.message || String(error)}\n\n后端日志：\n${BACKEND_LOG}`,
    );
    await stopBackend();
    app.quit();
  }
}

const gotSingleInstanceLock = app.requestSingleInstanceLock();
if (!gotSingleInstanceLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });

  app.whenReady().then(startApplication);

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow(backendPort);
    }
  });

  app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') {
      app.quit();
    }
  });

  let quitInProgress = false;
  app.on('before-quit', (event) => {
    if (quitInProgress) {
      return;
    }
    event.preventDefault();
    quitInProgress = true;
    stopBackend().finally(() => app.exit(0));
  });

  for (const signal of ['SIGTERM', 'SIGINT']) {
    process.on(signal, () => {
      stopBackend().finally(() => app.exit(0));
    });
  }
  if (process.platform !== 'win32') {
    process.on('SIGHUP', () => {
      stopBackend().finally(() => app.exit(0));
    });
  }
}
