const pluginListeners = {};
export function onPlugin(name, fn) { (pluginListeners[name] ||= new Set()).add(fn); return () => pluginListeners[name].delete(fn); }
export function emitPlugin(name, data) { for (const fn of pluginListeners[name] || []) { try { fn(data); } catch (err) { console.error(err); } } }
