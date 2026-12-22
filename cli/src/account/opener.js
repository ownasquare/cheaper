'use strict';
// Open the sign-in address in the system browser.
//
// Why this is not src/openurl.js: that helper hands Windows `cmd /c start "" <url>`, and cmd treats `&` as a command
// separator. The authorize address is `.../authorize?response_type=code&client_id=...&state=...`, so cmd would cut it at the
// first `&` and the browser would open an address with no state, no challenge and no redirect. Here Windows goes through
// `rundll32 url.dll,FileProtocolHandler <url>`, which takes the address as ONE argument and involves no shell. macOS uses
// `open`, everything else `xdg-open`.
//
// A launcher that is missing (a headless Linux box has no xdg-open) reports through the child's asynchronous 'error' event,
// which would crash the process if nobody listened. The caller passes `onError` so the address can be printed instead.

const { spawn } = require('child_process');

function openUrl(url, onError, o) {
  const opts = o || {};
  const sp = opts.spawn || spawn;
  const platform = opts.platform || process.platform;
  let cmd; let args;
  if (platform === 'darwin') { cmd = 'open'; args = [url]; }
  else if (platform === 'win32') { cmd = 'rundll32.exe'; args = ['url.dll,FileProtocolHandler', url]; }
  else { cmd = 'xdg-open'; args = [url]; }
  try {
    const child = sp(cmd, args, { detached: true, stdio: 'ignore', windowsHide: true });
    if (child && typeof child.on === 'function') child.on('error', () => { if (typeof onError === 'function') onError(); });
    if (child && typeof child.unref === 'function') child.unref();
    return true;
  } catch (e) {
    return false;
  }
}

module.exports = { openUrl };
