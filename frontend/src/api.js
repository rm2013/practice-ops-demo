const API_BASE = "";

function buildHeaders(identity, bgToken, extra = {}) {
  const headers = { "Content-Type": "application/json", ...extra };
  if (identity?.id) headers["X-Demo-User"] = identity.id;
  if (identity?.role) headers["X-Demo-Role"] = identity.role;
  if (bgToken) headers["X-Break-Glass"] = bgToken;
  return headers;
}

async function parse(res) {
  let data = null;
  try {
    data = await res.json();
  } catch (e) {
    data = { error: "Non-JSON response" };
  }
  if (!res.ok) {
    const err = new Error(data?.error || `Request failed (${res.status})`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

export async function apiGet(path, { identity, asOf, bgToken } = {}) {
  let url = `${API_BASE}${path}`;
  if (asOf) {
    url += `${url.includes("?") ? "&" : "?"}as_of=${encodeURIComponent(asOf)}`;
  }
  const res = await fetch(url, { headers: buildHeaders(identity, bgToken) });
  return parse(res);
}

export async function apiPost(path, body, { identity, bgToken } = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: buildHeaders(identity, bgToken),
    body: JSON.stringify(body ?? {}),
  });
  return parse(res);
}
