import { json } from './api.js';
import { $, esc, icon, sleep, toast } from './dom.js';
import { T } from './i18n.js';
import { loadPluginCount } from './plugins-page.js';
import { refreshHealth } from './sidebar.js';
import { state } from './state.js';
import { newSession, openSession, setView } from './views.js';

export async function waitForRestart() {
  const before = state.generation; const notice = $('notice');
  notice.innerHTML = `${icon('spinner', 'ico spin')}<span>${esc(T.restarting)}</span>`; notice.hidden = false;
  for (let i = 0; i < 240; i++) {
    await sleep(1000);
    const h = await refreshHealth();
    if (h && h.generation !== before) {
      notice.innerHTML = `${icon('check')}<span>${esc(T.restarted(h.generation))}</span>`;
      setTimeout(() => { notice.hidden = true; }, 4000);
      loadPluginCount();
      if (state.current && state.session?.temporary) { const [view, panel] = [state.view, state.panel]; toast(T.temporaryGone); newSession(); if (view !== 'chat') setView(view, panel); return h; }  // it lived in the last process
      if (state.current) {
        for (let j = 0; j < 20; j++) {
          const s = await json('/sessions/' + state.current);
          if (s.busy) break;
          await sleep(400);
        }
        await openSession(state.current);
      }
      return h;
    }
  }
  notice.innerHTML = `${icon('alert')}<span>${esc(T.restartFailed)}</span>`;
  return null;
}
