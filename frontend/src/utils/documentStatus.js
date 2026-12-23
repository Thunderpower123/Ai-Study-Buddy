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

export function visionUsageText(document) {
  const stats = document?.visionStats;
  if (document?.status !== "ready" || !stats) return null;
  const parts = [
    `Vision: ${stats.pages_vision ?? 0}/${stats.pages_scanned ?? 0} scanned pages`,
    `${Number(stats.input_tokens || 0).toLocaleString("en-US")} input tokens`,
    `${Number(stats.output_tokens || 0).toLocaleString("en-US")} output tokens`,
    `estimated $${Number(stats.estimated_cost_usd || 0).toFixed(4)}`,
  ];
  if (stats.pages_failed_vision) parts.push(`${stats.pages_failed_vision} vision failures`);
  if (stats.pages_skipped_budget) parts.push(`${stats.pages_skipped_budget} skipped at budget limit`);
  if (stats.pages_vision) parts.push("review handwritten equations");
  return parts.join("; ");
}
