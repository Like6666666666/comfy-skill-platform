const { contextBridge } = require('electron');

contextBridge.exposeInMainWorld('desktop', {
  platform: process.platform,
  electronVersion: process.versions.electron,
  isPackaged: Boolean(process.resourcesPath),
});
