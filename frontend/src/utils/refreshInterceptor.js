// F26: transparent access-token refresh.
// On a 401 the interceptor calls POST /users/refresh once (shared by all concurrent requests),
// then retries the original request one time. If the refresh fails, onAuthFailure() runs once
// (the app clears its user and the route guard sends the person to login) and the original
// 401 is rejected. Kept free of import.meta and React so it can be tested with plain Node.

// Requests whose 401 means "bad credentials", not "expired token".
const NO_REFRESH_PATHS = ["/users/refresh", "/users/login", "/users/register", "/users/google"];

export function attachRefreshInterceptor(api, { onAuthFailure = () => {} } = {}) {
  let refreshing = null;

  const refreshOnce = () => {
    if (!refreshing) {
      refreshing = api
        .post("/users/refresh", null, { _noRefresh: true })
        .finally(() => { refreshing = null; });
    }
    return refreshing;
  };

  api.interceptors.response.use(
    (response) => response,
    async (error) => {
      const original = error.config;
      const skip =
        error.response?.status !== 401 ||
        !original ||
        original._retried ||
        original._noRefresh ||
        NO_REFRESH_PATHS.some((p) => original.url?.includes(p));
      if (skip) return Promise.reject(error);

      original._retried = true;
      try {
        await refreshOnce();
      } catch {
        onAuthFailure();
        return Promise.reject(error);
      }
      return api(original);
    },
  );
}
