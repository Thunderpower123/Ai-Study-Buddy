import { test } from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ReactMarkdown from "react-markdown";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { normalizeMathDelimiters } from "../src/utils/markdownMath.js";
import { linkCitations } from "../src/utils/citations.js";

test("model LaTeX renders as a KaTeX fraction with citations outside math", () => {
  const input = String.raw`Synchronous speed is \[N_s=\frac{120f}{P}\,\text{rpm}\], where \(f\) is frequency. [4]`;
  const markdown = linkCitations(normalizeMathDelimiters(input), [{citation:4,documentId:"doc",pageStart:2}]);
  const html = renderToStaticMarkup(React.createElement(ReactMarkdown, {remarkPlugins:[remarkMath],rehypePlugins:[rehypeKatex]}, markdown));
  assert.ok(html.includes('class="katex"'));
  assert.ok(html.includes('class="mfrac"'));
  assert.ok(html.includes('/api/documents/doc/original?page=2'));
});
test("code fences, inline code and unclosed fences keep literal LaTeX", () => {
  for (const input of [String.raw`Use \`\(x\)\` literally`.replaceAll('\\`','`'), '```latex\n\\[x\\]\n```', '~~~latex\n\\(x\\)\n~~~', '```latex\n\\[x\\]']) {
    assert.equal(normalizeMathDelimiters(input),input);
  }
});
test("existing dollar math remains unchanged and matrix indices are not citation links", () => {
  const input=String.raw`$x[1]$ and $$N_s=120f/P$$. [1]`;
  assert.equal(normalizeMathDelimiters(input),input);
  const result=linkCitations(input,[{citation:1,documentId:"doc"}]);
  assert.ok(result.startsWith('$x[1]$'));
  assert.ok(result.endsWith('[1](/api/documents/doc/original)'));
});
test("ordinary parentheses and units are preserved",()=>assert.equal(normalizeMathDelimiters('frequency (Hz), poles (P)'), 'frequency (Hz), poles (P)'));
