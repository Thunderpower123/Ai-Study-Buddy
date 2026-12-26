// Preserve user-facing validation and quota messages from the API.
export function apiErrorMessage(error, fallback = "Couldn't get a response. Try again.") {
  const status = error?.response?.status;
  const message = error?.response?.data?.message;
  if ([400, 413, 422, 429, 504].includes(status) && typeof message === "string") return message;
  return fallback;
}
