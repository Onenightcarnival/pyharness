const listeners = {};
export function on(name, fn) {
  listeners[name] ||= new Set();
  listeners[name].add(fn);
  return () => listeners[name].delete(fn);
}
export function emit(name, data) {
  for (const fn of listeners[name] || []) {
    try {
      fn(data);
    } catch (err) {
      console.error(err);
    }
  }
}
