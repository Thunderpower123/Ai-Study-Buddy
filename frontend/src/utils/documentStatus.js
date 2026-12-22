export function documentStatus(document) {
  const status = document?.status || "ready";
  const labels = {
    uploading: "Uploading",
    pending: "Queued",
    processing: "Processing",
    ready: "Ready",
    failed: "Failed",
  };
  return {
    label: labels[status] || "Unknown",
    tone: status === "failed" ? "error" : status === "ready" ? "ready" : "active",
    detail: status === "failed" ? document?.error || "Ingestion failed" : "",
  };
}

export function hasActiveIngestion(documents) {
  return documents
    .some(document => ["uploading", "pending", "processing"]
    .includes(document.status)
  );
}
