// Static assets plus a same-origin proxy for the FastAPI backend.
// The browser only talks to this site, so session cookies stay first-party.
// BACKEND_URL is a Worker secret (for example https://studypilot-api.onrender.com).
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const isApi = url.pathname.startsWith('/api/');
    const isHealth = url.pathname === '/health' || url.pathname.startsWith('/health/');
    if (isApi || isHealth) {
      const backend = (env.BACKEND_URL || '').replace(/\/$/, '');
      if (!backend) {
        return new Response(JSON.stringify({ detail: 'Backend not configured' }), {
          status: 503,
          headers: { 'content-type': 'application/json' },
        });
      }
      const target = backend + url.pathname + url.search;
      const headers = new Headers(request.headers);
      // The backend checks Origin/Referer for cross-site writes. The request is
      // already same-origin with this site, so present it as same-origin with
      // the backend.
      headers.set('origin', new URL(backend).origin);
      if (headers.has('referer')) {
        headers.set('referer', new URL(backend).origin + '/');
      }
      headers.delete('host');
      const init = {
        method: request.method,
        headers,
        body: ['GET', 'HEAD'].includes(request.method) ? undefined : request.body,
        redirect: 'manual',
      };
      return fetch(target, init);
    }
    return env.ASSETS.fetch(request);
  },
};
