/** Longest result text a note carries, in characters. */
const MAX_RESULT = 1500;
const MAX_INSTRUCTION = 300;
/** Entries of the record a call starts with, at most. */
export const MAX_MEMORY_ENTRIES = 60;
/** Characters of the record a call starts with, at most. */
export const MAX_MEMORY_CHARS = 8000;

/**
 * Markdown as the plain text a voice reads: code fences, link targets and marks removed.
 * @param {string} text
 */
export function plainText(text) {
  return text
    .replace(/```[^\n]*\n?/g, "")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/^\s{0,3}(?:#{1,6}|>|[-*+]|\d+\.)\s+/gm, "")
    .replace(/(\*\*|__|~~|`)/g, "")
    .replace(/(^|[\s(])[*_]([^*_\n]+)[*_](?=$|[\s).,;:!?])/g, "$1$2");
}

function clip(text, limit) {
  const flat = plainText(text).replace(/\s+/g, " ").trim();
  return flat.length <= limit ? flat : `${flat.slice(0, limit)}…`;
}

/**
 * A template of the harness's `[notes]` with its `${name}` places filled.
 * @param {string} template
 * @param {Record<string, string>} [values]
 */
export function fill(template, values = {}) {
  return template.replace(/\$\{(\w+)\}/g, (_, name) => values[name] ?? "");
}

/**
 * What the page tells the live model about the session's work, worded by the harness's `[notes]` texts.
 *
 * | function                               | text                                                          |
 * |----------------------------------------|---------------------------------------------------------------|
 * | `describeWork(work)`                   | the work's current state                                      |
 * | `noteOf(event, remembered?)`           | `{text, announce}` of one work event; undefined for none      |
 * | `commandReply(action, outcome, work)`  | the reply of a task function                                  |
 * | `refusal(kind, text?)`                 | the reply of a task function that was not run                 |
 * | `noteTurn(note)`                       | a note as a conversation turn                                 |
 * | `memoryTurns(entries)`                 | `{turns, count}`: the latest part of a voice record as turns  |
 *
 * @param {Record<string, string>} texts
 */
export function createNotes(texts) {
  function describeWork(work) {
    const subject =
      work.instruction === "" ? "" : fill(texts.subject, { text: clip(work.instruction, MAX_INSTRUCTION) });
    const latest = work.progress === "" ? "" : fill(texts.latest, { text: clip(work.progress, MAX_INSTRUCTION) });
    if (work.phase === "running") return fill(texts.running, { subject, latest });
    if (work.phase === "waiting") return fill(texts.waiting, { subject });
    if (work.phase === "stopping") return texts.stopping;
    if (work.phase === "stuck") return texts.stuck;
    const { result } = work;
    if (result === undefined) return texts.idle;
    if (result.kind === "done") return fill(texts.idle_done, { text: clip(result.text, MAX_RESULT) || texts.no_text });
    if (result.kind === "failed") return fill(texts.idle_failed, { text: clip(result.text, MAX_RESULT) });
    return texts.idle_stopped;
  }

  /** @param {boolean} [remembered] the note recounts an earlier call: no reminder to keep it in the background */
  function noteOf(event, remembered = false) {
    const text = event.text ?? "";
    const announce = event.speak === true;
    const reminder = announce || remembered ? "" : texts.background;
    const brief = { text: clip(text, MAX_INSTRUCTION) };
    const result = { text: clip(text, MAX_RESULT) };
    switch (event.kind) {
      case "started":
        return { text: text === "" ? texts.event_started : fill(texts.event_started_on, brief), announce };
      case "merged":
        return { text: fill(texts.event_merged, brief), announce };
      case "typed":
        return { text: fill(texts.event_typed, brief) + reminder, announce };
      case "progress":
        return { text: fill(texts.event_progress, brief), announce };
      case "waiting":
        return { text: announce ? texts.event_waiting_announce : texts.event_waiting, announce };
      case "resumed":
        return { text: texts.event_resumed, announce };
      case "stopping":
        return { text: texts.event_stopping, announce };
      case "done":
        return { text: fill(texts.event_done, { text: result.text || texts.no_text }) + reminder, announce };
      case "failed":
        return { text: fill(texts.event_failed, result) + reminder, announce };
      case "stopped":
        return { text: texts.event_stopped, announce };
      case "stuck":
        return { text: texts.event_stuck, announce };
      default:
        return undefined;
    }
  }

  function commandReply(action, outcome, work) {
    if (outcome === "stuck") return texts.reply_stuck;
    if (action === "stop") {
      if (outcome === "none") return texts.reply_stop_none;
      return work.phase === "idle" ? texts.reply_stopped : texts.reply_stopping;
    }
    if (outcome === "stopping") return texts.reply_busy_stopping;
    if (outcome === "none") return texts.reply_add_none;
    if (outcome === "merged") return texts.reply_merged;
    if (work.phase === "idle" && work.result?.kind === "failed")
      return fill(texts.reply_not_started, { text: clip(work.result.text, MAX_RESULT) });
    return texts.reply_started;
  }

  /**
   * The reply of a task function that was not run: `empty` (no instruction), `unknown` (no such function),
   * `refused` (the workspace did not take it).
   */
  const refusal = (kind, text = "") => fill(texts[`reply_${kind}`], { text });

  const noteTurn = (note) => `${texts.note_prefix}${note.announce ? ` ${texts.announce}` : ""} ${note.text}`;

  /** One record entry as a turn of the model's memory; undefined for an entry the model has no use for. */
  function memoryOf(entry) {
    if (!("kind" in entry)) return { role: entry.role, text: entry.text };
    if (entry.kind === "action") {
      const brief = { text: clip(entry.text, MAX_INSTRUCTION) };
      const said = entry.action === "stop" ? texts.memory_stop : fill(texts[`memory_${entry.action}`], brief);
      return { role: "user", text: `${texts.note_prefix} ${said}` };
    }
    if (entry.kind === "notice") {
      const note = noteOf({ kind: entry.event, ...(entry.text === "" ? {} : { text: entry.text }) }, true);
      return note === undefined ? undefined : { role: "user", text: `${texts.note_prefix} ${note.text}` };
    }
    return undefined;
  }

  /**
   * Utterances keep their side; commands and notices become workspace notes on the user's side. Neighbouring
   * turns of one side are joined; a note that says what the turns are leads them.
   * @param {object[]} entries the record, oldest first
   */
  function memoryTurns(entries) {
    const picked = [];
    let chars = 0;
    for (let index = entries.length - 1; index >= 0 && picked.length < MAX_MEMORY_ENTRIES; index -= 1) {
      const turn = memoryOf(entries[index]);
      if (turn === undefined) continue;
      if (chars + turn.text.length > MAX_MEMORY_CHARS) break;
      chars += turn.text.length;
      picked.unshift(turn);
    }
    if (picked.length === 0) return { turns: [], count: 0 };
    const turns = [{ role: "user", text: `${texts.note_prefix} ${texts.memory_lead}` }];
    for (const turn of picked) {
      const last = turns[turns.length - 1];
      if (last.role === turn.role) turns[turns.length - 1] = { role: last.role, text: `${last.text}\n${turn.text}` };
      else turns.push(turn);
    }
    return { turns, count: picked.length };
  }

  return { describeWork, noteOf, commandReply, refusal, noteTurn, memoryTurns };
}
