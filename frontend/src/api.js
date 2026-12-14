async function request(path, options) {
  const resp = await fetch(path, options);
  let body = null;
  try {
    body = await resp.json();
  } catch {
    body = null;
  }
  if (!resp.ok) {
    const error = new Error((body && body.detail) || 'network');
    error.code = typeof body?.detail === 'string' ? body.detail : 'network';
    error.status = resp.status;
    throw error;
  }
  return body;
}

export const getConfig = () => request('/api/config');
export const getReport = (slug) => request(`/api/reports/${slug}`);
export const createReport = (payload) =>
  request('/api/reports', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(payload),
  });
