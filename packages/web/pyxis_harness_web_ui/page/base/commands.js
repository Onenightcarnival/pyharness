import { toast } from "./dom.js";
import { T } from "./i18n.js";

const commands = {};
export function registerCommand(owner, spec) {
  const name = String(spec.name || "")
    .toLowerCase()
    .replace(/[^a-z0-9_-]/g, "");
  if (!name || typeof spec.run !== "function")
    throw new Error("registerCommand({ name, run }) needs a name and a run function");
  commands[name] = { ...spec, name, owner };
  return () => {
    if (commands[name]?.owner === owner) delete commands[name];
  };
}
export function commandList() {
  return Object.values(commands)
    .filter((c) => !c.when || c.when())
    .sort((a, b) => (a.order ?? 50) - (b.order ?? 50) || a.name.localeCompare(b.name));
}
export async function runCommand(name, args) {
  const cmd = commands[name];
  if (!cmd || (cmd.when && !cmd.when())) {
    toast(T.unknownCommand(name));
    return;
  }
  try {
    await cmd.run(args || "");
  } catch (err) {
    toast(err.message);
  }
}
