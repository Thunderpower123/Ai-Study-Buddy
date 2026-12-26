import { normalizeMathDelimiters } from "../utils/markdownMath.js";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";
import { linkCitations, originalDocumentUrl } from "../utils/citations";
import "katex/dist/katex.min.css";
import "highlight.js/styles/github-dark.css";
import "../styles/CitedAnswer.css";

const apiBase = import.meta.env.VITE_API_URL
  ? `${import.meta.env.VITE_API_URL}/api` : "/api";

export default function CitedAnswer({ answer, sources = [] }) {
  const [preview, setPreview] = useState(null);
  const groups = new Map();
  for (const source of sources) {
    const key = source.filename || "Document";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(source);
  }
  return <>
    <div className="cited-answer">
      <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex, rehypeHighlight]}
        components={{ a: ({ href, children, ...props }) =>
          <a href={href} target="_blank" rel="noopener noreferrer" {...props}>{children}</a> }}>
        {linkCitations(normalizeMathDelimiters(answer), sources, apiBase)}
      </ReactMarkdown>
    </div>
    {groups.size > 0 && <div className="cited-sources" aria-label="Sources">
      <span className="cited-sources-title">Sources</span>
      {[...groups].map(([filename, items]) => <div className="cited-source-group" key={filename}>
        <strong>{filename}</strong>
        {items.map((source, index) => source.documentId
          ? <button type="button" className="cited-preview-trigger" key={index}
              onClick={() => setPreview({
                title: `${filename} · ${source.section || "Document"}`,
                url: originalDocumentUrl(source.documentId, source.pageStart, apiBase),
              })}>
              [{source.citation || index + 1}] {source.section || "Document"}</button>
          : <span key={index}>[{source.citation || index + 1}] {source.section || "Document"}</span>)}
      </div>)}
    </div>}
    {preview && <aside className="cited-preview" aria-label="Original document preview">
      <header><strong>{preview.title}</strong>
        <a href={preview.url} target="_blank" rel="noopener noreferrer">Open in new tab</a>
        <button type="button" onClick={() => setPreview(null)} aria-label="Close document preview">×</button>
      </header>
      <iframe title={preview.title} src={preview.url} />
    </aside>}
  </>;
}
