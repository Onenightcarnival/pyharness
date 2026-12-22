import { expect, test } from "bun:test";
import { hunks, lineDiff, MAX_LINES } from "../../packages/evolve/pyxis_harness_evolve/diff.js";

const marks = { same: " ", added: "+", removed: "-" };
const shown = (lines) => lines.map((line) => marks[line.type] + line.text);

test("a line difference keeps the common lines and marks the rest", () => {
  expect(shown(lineDiff("a\nb\nc\n", "a\nx\nc\nd\n"))).toEqual([" a", "-b", "+x", " c", "+d"]);
  expect(shown(lineDiff("", "a\nb"))).toEqual(["+a", "+b"]);
  expect(shown(lineDiff("a\n", ""))).toEqual(["-a"]);
  expect(lineDiff("same\n", "same")).toEqual([{ type: "same", text: "same" }]);
});

test("texts past the line limit are shown as replaced", () => {
  const long = `${Array.from({ length: MAX_LINES + 1 }, (_, i) => `l${i}`).join("\n")}\n`;
  const diff = lineDiff(long, "l0\n");
  expect(diff.filter((line) => line.type === "removed")).toHaveLength(MAX_LINES + 1);
  expect(diff.at(-1)).toEqual({ type: "added", text: "l0" });
});

test("hunks keep the context around each change", () => {
  const before = Array.from({ length: 20 }, (_, i) => `l${i}`);
  const after = before.map((line, i) => (i === 3 || i === 15 ? `${line}!` : line));
  const found = hunks(lineDiff(before.join("\n"), after.join("\n")), 1).map(shown);
  expect(found).toEqual([
    [" l2", "-l3", "+l3!", " l4"],
    [" l14", "-l15", "+l15!", " l16"],
  ]);
  expect(hunks(lineDiff("a\nb", "a\nb"))).toEqual([]);
});
