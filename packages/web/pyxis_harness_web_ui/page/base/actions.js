const providers = {};
export function provide(actions) {
  Object.assign(providers, actions);
}
export function act(name, ...args) {
  const fn = providers[name];
  if (!fn) throw new Error(`no region provides ${name}`);
  return fn(...args);
}
