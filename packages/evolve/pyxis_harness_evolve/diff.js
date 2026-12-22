/** Above this many lines on either side the texts are shown as fully replaced. */
export const MAX_LINES = 1500;

/** @param {string} text */
const linesOf = (text) => (text === "" ? [] : text.replace(/\n$/, "").split("\n"));

/**
 * Line-by-line difference by longest common subsequence.
 * @param {string} before
 * @param {string} after
 * @returns {{type: "same" | "added" | "removed", text: string}[]} every line of both texts, in order
 */
export function lineDiff(before, after) {
  const a = linesOf(before);
  const b = linesOf(after);
  /** @type {{type: "same" | "added" | "removed", text: string}[]} */
  const result = [];
  if (a.length > MAX_LINES || b.length > MAX_LINES) {
    for (const text of a) result.push({ type: "removed", text });
    for (const text of b) result.push({ type: "added", text });
    return result;
  }
  const width = b.length + 1;
  const table = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i -= 1)
    for (let j = b.length - 1; j >= 0; j -= 1)
      table[i * width + j] =
        a[i] === b[j]
          ? table[(i + 1) * width + j + 1] + 1
          : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      result.push({ type: "same", text: a[i] });
      i += 1;
      j += 1;
    } else if (table[(i + 1) * width + j] >= table[i * width + j + 1]) {
      result.push({ type: "removed", text: a[i] });
      i += 1;
    } else {
      result.push({ type: "added", text: b[j] });
      j += 1;
    }
  }
  for (; i < a.length; i += 1) result.push({ type: "removed", text: a[i] });
  for (; j < b.length; j += 1) result.push({ type: "added", text: b[j] });
  return result;
}

/**
 * The changed lines with `context` unchanged lines around them.
 * @template {{type: string}} T
 * @param {T[]} diff
 * @param {number} [context]
 * @returns {T[][]} hunks in order; none when nothing changed
 */
export function hunks(diff, context = 2) {
  const keep = new Uint8Array(diff.length);
  diff.forEach((line, index) => {
    if (line.type === "same") return;
    for (let k = Math.max(0, index - context); k <= Math.min(diff.length - 1, index + context); k += 1) keep[k] = 1;
  });
  /** @type {T[][]} */
  const result = [];
  /** @type {T[] | null} */
  let current = null;
  diff.forEach((line, index) => {
    if (!keep[index]) {
      current = null;
      return;
    }
    if (!current) {
      current = [];
      result.push(current);
    }
    current.push(line);
  });
  return result;
}
