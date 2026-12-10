import {validateProject, projectSignature} from '../model.js';
import {USB_FILTER, withScreen, delay, draining} from './protocol.js';
import {Session} from './runtime.js';

// Each tab owns at most one chooser or active session. Permission is requested only on Connect.
let occupied = false;

async function claimBrowser() {
  // A USB port is released between polls. Hold a same-origin lock across those gaps.
  const locks = globalThis.navigator.locks;
  if (!locks) return () => {};
  let release;
  const hold = new Promise(resolve => { release = resolve; });
  let granted, deny;
  const acquired = new Promise((resolve, reject) => { granted = resolve; deny = reject; });
  locks.request('l99-studio-display', {ifAvailable: true}, async lock => {
    if (!lock) {
      deny(new Error('Another Studio tab is using the keyboard. Disconnect it there first.'));
      return;
    }
    granted();
    await hold;
  }).catch(deny);
  await acquired;
  return release;
}

export async function connectDevice(raw, {onStatus, onEvent, readValue} = {}) {
  const serial = globalThis.navigator?.serial;
  if (!serial || !globalThis.isSecureContext) {
    throw new Error('Open Studio in desktop Chrome or Edge on HTTPS or localhost to connect over USB.');
  }
  if (occupied) throw new Error('Disconnect the current keyboard session first.');
  occupied = true;
  let port;
  let removeListeners;
  let release;
  function cleanup() {
    removeListeners?.();
    occupied = false;
    const pending = port && draining(port);
    if (pending && release) pending.then(release);
    else release?.();
  }
  try {
    // Call requestPort in the original click handler, before waiting on hashing or disk I/O.
    const project = validateProject(raw);
    port = await serial.requestPort({filters: [USB_FILTER]});
    const info = port.getInfo();
    if (info.usbVendorId !== USB_FILTER.usbVendorId || info.usbProductId !== USB_FILTER.usbProductId) {
      throw new Error('Select the AULA L99 display in normal wired mode.');
    }
    release = await claimBrowser();
    const controller = new AbortController();
    const signal = controller.signal;
    let endedBy = '';
    function stop(reason) {
      if (signal.aborted) return;
      endedBy = reason;
      controller.abort(new Error(reason));
    }
    const unplug = event => { if ((event.port || event.target) === port) stop('Keyboard disconnected.'); };
    const leave = () => stop('Disconnected');
    serial.addEventListener('disconnect', unplug);
    globalThis.addEventListener?.('pagehide', leave);
    removeListeners = () => {
      serial.removeEventListener('disconnect', unplug);
      globalThis.removeEventListener?.('pagehide', leave);
    };
    const session = new Session(project, await projectSignature(project), readValue);
    let status = '';
    let connected = true;
    const report = value => {
      if (status !== value) {
        status = value;
        onStatus?.(value);
      }
    };
    const poll = async () => {
      const {status: next, ready, pageId} = await withScreen(port, signal, screen => session.poll(screen));
      signal.throwIfAborted();
      report(next);
      if (ready) {
        const event = session.dispatch(ready, pageId);
        onEvent?.(event);
      }
    };
    // Probe the page register before handing back a handle. Normal USB and bootloader share USB IDs.
    await poll();
    const closed = (async () => {
      try {
        while (!signal.aborted) {
          await delay(2000, signal);
          await poll();
        }
      } catch (error) {
        if (!endedBy) endedBy = 'Disconnected · ' + describe(error);
      } finally {
        connected = false;
        cleanup();
        report(endedBy || 'Disconnected');
      }
    })();
    return {
      get connected() { return connected; },
      get status() { return status; },
      closed,
      async disconnect() { stop('Disconnected'); await closed; }
    };
  } catch (error) {
    cleanup();
    if (error?.name === 'NotFoundError' && !port) throw new Error('No L99 display was selected.');
    if (error?.name === 'SecurityError') throw new Error('USB access requires the Connect button in a secure browser tab.');
    if (port) throw new Error(describe(error), {cause: error});
    throw error;
  }
}

function describe(error) {
  if (['NetworkError', 'InvalidStateError', 'NotReadableError'].includes(error?.name)) {
    return 'The browser could not use this port. Close the desktop companion or updater, then reconnect in normal wired mode.';
  }
  return error?.message || 'Could not reach the L99 display.';
}
