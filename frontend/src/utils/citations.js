import { mapMarkdownProse } from "./markdownMath.js";

export function originalDocumentUrl(documentId, pageStart, apiBase = "/api") {
  const url = `${apiBase}/documents/${encodeURIComponent(documentId)}/original`;
  return Number.isInteger(pageStart) && pageStart > 0 ? `${url}?page=${pageStart}` : url;
}

export function linkCitations(answer, sources = [], apiBase = "/api") {
  const byNumber = new Map(sources.filter(source => source.citation && source.documentId)
    .map(source => [source.citation, source]));
  return mapMarkdownProse(answer, text => text.replace(/\[([0-9]+)\]/g, (match, number) => {
    const source = byNumber.get(Number(number));
    return source ? `[${number}](${originalDocumentUrl(source.documentId, source.pageStart, apiBase)})` : match;
  }), true);
}
