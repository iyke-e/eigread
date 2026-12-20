import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("loudrDesktop", {
  backendUrl: "http://127.0.0.1:8765",
  wsUrl: "ws://127.0.0.1:8765/ws",
  onResume: (cb: () => void) => {
    const listener = () => cb();
    ipcRenderer.on("app:resume", listener);
    return () => ipcRenderer.removeListener("app:resume", listener);
  },
  resizeHeight: (height: number) => ipcRenderer.send("window:resize", height),
  minimize: () => ipcRenderer.send("window:minimize"),
  close: () => ipcRenderer.send("window:close"),
});
