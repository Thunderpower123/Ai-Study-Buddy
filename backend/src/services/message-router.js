const greeting = /^(?:hi|hello|hey|good\s+(?:morning|afternoon|evening))[!.\s]*$/i;

export function routeMessage(message) {
  const text = String(message || "").trim();
  if (greeting.test(text)) return "greeting";
  const statusVerb = /\b(?:upload(?:ed|s|ing)?|added|attached|sent|have|has|there|list|which|what|many|status|ready|processed|processing|failed)\b/i;
  const fileNoun = /\b(?:files?|documents?|pdfs?|notes?|uploads?|attachments?)\b/i;
  if (statusVerb.test(text) && fileNoun.test(text) && !/\b(?:summari[sz]e|explain|overview|quiz|question|teach)\b/i.test(text)) return "file_status";
  return "rag";
}

export function fileStatusAnswer(documents) {
  if (!documents.length) return "There are no files in this session yet.";
  const counts = documents.reduce((acc, doc) => {
    const status = doc.status || "ready";
    acc[status] = (acc[status] || 0) + 1;
    return acc;
  }, {});
  const names = documents.map(doc => `${doc.filename} (${doc.status || "ready"})`).join(", ");
  return `This session has ${documents.length} file${documents.length === 1 ? "" : "s"}: ${names}.`;
}
