// Apply a text transform without rewriting code fences, inline code, or (optionally) dollar math.
export function mapMarkdownProse(input, transform, protectMath = false) {
  const source = String(input || "");
  let output = "", start = 0, i = 0;
  function preserve(end) {
    output += transform(source.slice(start, i)) + source.slice(i, end);
    start = end; i = end;
  }
  while (i < source.length) {
    if (i === 0 || source[i - 1] === "\n") {
      const fence = source.slice(i).match(/^ {0,3}(`{3,}|~{3,})[^\n]*(?:\n|$)/);
      if (fence) {
        const marker = fence[1][0], size = fence[1].length;
        const closing = new RegExp(`^ {0,3}${marker}{${size},}[ \\t]*(?:\\n|$)`, "gm");
        closing.lastIndex = i + fence[0].length;
        const match = closing.exec(source);
        preserve(match ? match.index + match[0].length : source.length);
        continue;
      }
    }
    if (source[i] === "`") {
      const marker = source.slice(i).match(/^`+/)[0];
      const end = source.indexOf(marker, i + marker.length);
      if (end >= 0) { preserve(end + marker.length); continue; }
    }
    if (protectMath && source[i] === "$" && source[i - 1] !== "\\") {
      const marker = source.startsWith("$$", i) ? "$$" : "$";
      let end = source.indexOf(marker, i + marker.length);
      while (end >= 0 && source[end - 1] === "\\") end = source.indexOf(marker, end + marker.length);
      if (end >= 0) { preserve(end + marker.length); continue; }
    }
    i++;
  }
  return output + transform(source.slice(start));
}

export function normalizeMathDelimiters(answer) {
  return mapMarkdownProse(answer, text => text
    .replace(/\\\[([\s\S]+?)\\\]/g, (_, math) => `\n$$\n${math.trim()}\n$$\n`)
    .replace(/\\\(([\s\S]+?)\\\)/g, (_, math) => `$${math.trim()}$`), true);
}
