import {
  app,
  BrowserWindow,
  globalShortcut,
  ipcMain,
  Menu,
  nativeImage,
  powerMonitor,
  screen,
  Tray,
} from "electron";
import { ChildProcess, spawn } from "child_process";
import * as fs from "fs";
import * as path from "path";

const BACKEND_URL = "http://127.0.0.1:8765";
let mainWindow: BrowserWindow | null = null;
let tray: Tray | null = null;
let backendProc: ChildProcess | null = null;
let backendEnsurePromise: Promise<void> | null = null;
let isQuitting = false;

// Set Windows AppUserModelId & app name so Taskbar & Start Menu group cleanly under eigRead
app.setName("eigRead");
if (process.platform === "win32") {
  app.setAppUserModelId("com.eigread.desktop");
}

// Single-instance lock: clicking eigRead in Start Menu again brings existing controls to front!
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
}

function getAssetPath(filename: string): string {
  return path.join(__dirname, "..", "assets", filename);
}

function resolveBackendLaunch(): { command: string; args: string[]; cwd: string } {
  // Packaged Windows installer bundles standalone PyInstaller backend under resources/backend/
  if (app.isPackaged) {
    const bundledDir = path.join(process.resourcesPath, "backend");
    const bundledExe = path.join(bundledDir, "eigread-backend.exe");
    if (fs.existsSync(bundledExe)) {
      return { command: bundledExe, args: [], cwd: bundledDir };
    }
  }

  const backendDir = path.resolve(__dirname, "..", "..", "backend");
  const venvPy = path.join(backendDir, ".venv", "Scripts", "python.exe");
  const pythonBin = fs.existsSync(venvPy) ? venvPy : "python";
  return {
    command: pythonBin,
    args: ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765"],
    cwd: backendDir,
  };
}

async function ensureOllamaRunning(): Promise<void> {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1200);
    const res = await fetch("http://127.0.0.1:11434/api/tags", { signal: controller.signal });
    clearTimeout(timer);
    if (res.ok) return;
  } catch {
    // Not running yet — start Ollama silently in background if installed
  }

  const localAppData = process.env.LOCALAPPDATA || "";
  const ollamaExe = path.join(localAppData, "Programs", "Ollama", "ollama.exe");
  if (fs.existsSync(ollamaExe)) {
    try {
      const proc = spawn(ollamaExe, ["serve"], {
        detached: true,
        stdio: "ignore",
        windowsHide: true,
      });
      proc.unref();
    } catch {
      // ignore if Ollama cannot be started
    }
  }
}

async function isBackendAlive(): Promise<boolean> {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 3000);
    const res = await fetch(`${BACKEND_URL}/api/ping`, { signal: controller.signal });
    clearTimeout(timer);
    return res.ok;
  } catch {
    return false;
  }
}

async function ensureBackendRunning(): Promise<void> {
  if (backendEnsurePromise) {
    return backendEnsurePromise;
  }
  backendEnsurePromise = (async () => {
    if (backendProc && backendProc.exitCode === null && !backendProc.killed) {
      return;
    }
    if (await isBackendAlive()) {
      return;
    }

    const launch = resolveBackendLaunch();
    const proc = spawn(launch.command, launch.args, {
      cwd: launch.cwd,
      stdio: "pipe",
      windowsHide: true,
    });
    backendProc = proc;

    proc.stderr?.on("data", (chunk) => {
      const text = chunk.toString().trim();
      if (text) console.log("[eigread-backend]", text);
    });

    proc.on("exit", () => {
      if (backendProc === proc) {
        backendProc = null;
      }
      if (!isQuitting) {
        setTimeout(async () => {
          if (!isQuitting && !(await isBackendAlive())) {
            ensureBackendRunning().catch(() => {});
          }
        }, 3000);
      }
    });
  })().finally(() => {
    backendEnsurePromise = null;
  });
  return backendEnsurePromise;
}

function getTrayIcon() {
  const trayPng = getAssetPath("eigread-tray.png");
  if (fs.existsSync(trayPng)) {
    return nativeImage.createFromPath(trayPng);
  }
  const fullPng = getAssetPath("eigread.png");
  if (fs.existsSync(fullPng)) {
    return nativeImage.createFromPath(fullPng).resize({ width: 32, height: 32 });
  }
  return nativeImage.createEmpty();
}

function loadMainWindowUI(): void {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const distIndex = path.join(__dirname, "..", "dist", "index.html");
  const useViteDev = process.env.EIGREAD_DEV === "1" || !fs.existsSync(distIndex);
  if (useViteDev) {
    mainWindow.loadURL("http://localhost:5173").catch(() => {
      if (fs.existsSync(distIndex)) {
        mainWindow?.loadFile(distIndex);
      }
    });
  } else {
    mainWindow.loadFile(distIndex);
  }
}

function showAndRestoreControls(resetPosition = false): void {
  if (!mainWindow || mainWindow.isDestroyed()) {
    createWindow();
    return;
  }
  if (mainWindow.isMinimized()) {
    mainWindow.restore();
  }
  if (resetPosition) {
    const { width: screenW } = screen.getPrimaryDisplay().workAreaSize;
    const [winW] = mainWindow.getSize();
    mainWindow.setPosition(Math.max(16, screenW - winW - 28), 28);
  }
  mainWindow.show();
  mainWindow.setAlwaysOnTop(true, "screen-saver");
  mainWindow.moveTop();
  mainWindow.focus();
  mainWindow.webContents.send("app:resume");
}

function createTray(): void {
  if (tray) return;
  tray = new Tray(getTrayIcon());
  tray.setToolTip("eigRead — Click to show controls");
  tray.on("click", () => showAndRestoreControls(false));

  const contextMenu = Menu.buildFromTemplate([
    { label: "Show eigRead Controls", click: () => showAndRestoreControls(false) },
    { label: "Reset Window Position", click: () => showAndRestoreControls(true) },
    { type: "separator" },
    {
      label: "Read / Pause (Ctrl+Shift+R)",
      click: () => fetch(`${BACKEND_URL}/api/read/toggle`, { method: "POST" }).catch(() => {}),
    },
    {
      label: "Lock Active Window (Ctrl+Shift+L)",
      click: () =>
        fetch(`${BACKEND_URL}/api/window/lock-active`, { method: "POST" }).catch(() => {}),
    },
    {
      label: "Stop Reading (Ctrl+Shift+S)",
      click: () => fetch(`${BACKEND_URL}/api/read/stop`, { method: "POST" }).catch(() => {}),
    },
    { type: "separator" },
    {
      label: "Quit eigRead",
      click: () => {
        isQuitting = true;
        app.quit();
      },
    },
  ]);
  tray.setContextMenu(contextMenu);
}

function createWindow(): void {
  const { width: screenW } = screen.getPrimaryDisplay().workAreaSize;
  const winWidth = 510;
  const winHeight = 182;
  const iconIco = getAssetPath("eigread.ico");

  mainWindow = new BrowserWindow({
    title: "eigRead",
    icon: fs.existsSync(iconIco) ? iconIco : undefined,
    width: winWidth,
    height: winHeight,
    x: screenW - winWidth - 28,
    y: 28,
    frame: false,
    transparent: true,
    alwaysOnTop: true,
    resizable: false,
    skipTaskbar: false,
    hasShadow: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
    },
  });

  mainWindow.setAlwaysOnTop(true, "screen-saver");
  mainWindow.setContentProtection(true);
  loadMainWindowUI();

  mainWindow.webContents.on("did-fail-load", (_evt, errorCode, errorDesc) => {
    console.warn("[eigread-ui] load failed:", errorCode, errorDesc, "— retrying...");
    const distIndex = path.join(__dirname, "..", "dist", "index.html");
    setTimeout(() => {
      if (!mainWindow || mainWindow.isDestroyed()) return;
      if (fs.existsSync(distIndex)) {
        mainWindow.loadFile(distIndex);
      } else {
        loadMainWindowUI();
      }
    }, 1000);
  });

  mainWindow.webContents.on("render-process-gone", () => {
    setTimeout(() => loadMainWindowUI(), 500);
  });

  mainWindow.on("show", () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    mainWindow.setAlwaysOnTop(true, "screen-saver");
    if (!mainWindow.webContents.isDestroyed()) {
      mainWindow.webContents.send("app:resume");
    }
  });

  mainWindow.on("restore", () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    mainWindow.setAlwaysOnTop(true, "screen-saver");
    if (!mainWindow.webContents.isDestroyed()) {
      mainWindow.webContents.send("app:resume");
    }
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

function registerPowerRecovery(): void {
  const recover = async () => {
    await ensureBackendRunning();
    if (mainWindow && !mainWindow.isDestroyed()) {
      const url = mainWindow.webContents.getURL();
      if (!url || url === "about:blank") {
        loadMainWindowUI();
      }
      mainWindow.setAlwaysOnTop(true, "screen-saver");
      mainWindow.webContents.send("app:resume");
    }
  };

  powerMonitor.on("resume", () => {
    setTimeout(() => {
      recover().catch(() => {});
    }, 1200);
  });

  powerMonitor.on("unlock-screen", () => {
    setTimeout(() => {
      recover().catch(() => {});
    }, 600);
  });
}

function registerHotkeys(): void {
  globalShortcut.register("CommandOrControl+Shift+R", async () => {
    try {
      await fetch(`${BACKEND_URL}/api/read/toggle`, { method: "POST" });
    } catch (err) {
      console.error("Hotkey toggle failed:", err);
    }
  });

  globalShortcut.register("CommandOrControl+Shift+L", async () => {
    try {
      await fetch(`${BACKEND_URL}/api/window/lock-active`, { method: "POST" });
    } catch (err) {
      console.error("Hotkey lock-active failed:", err);
    }
  });

  globalShortcut.register("CommandOrControl+Shift+S", async () => {
    try {
      await fetch(`${BACKEND_URL}/api/read/stop`, { method: "POST" });
    } catch (err) {
      console.error("Hotkey stop failed:", err);
    }
  });
}

ipcMain.on("window:resize", (_evt, height: number) => {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const [w] = mainWindow.getSize();
  mainWindow.setSize(w, Math.max(160, Math.min(680, Math.round(height))), true);
});

ipcMain.on("window:minimize", () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.minimize();
  }
});

ipcMain.on("window:close", () => {
  isQuitting = true;
  app.quit();
});

app.on("second-instance", () => {
  showAndRestoreControls(false);
});

app.whenReady().then(async () => {
  ensureOllamaRunning().catch(() => {});
  await ensureBackendRunning();
  createWindow();
  createTray();
  registerHotkeys();
  registerPowerRecovery();
});

app.on("will-quit", () => {
  isQuitting = true;
  try {
    globalShortcut.unregisterAll();
  } catch {
    // ignore
  }
  if (tray && !tray.isDestroyed()) {
    try {
      tray.destroy();
    } catch {
      // ignore
    }
  }
  tray = null;
  if (backendProc && !backendProc.killed) {
    try {
      backendProc.kill();
    } catch {
      // ignore
    }
  }
});

app.on("window-all-closed", () => {
  app.quit();
});
