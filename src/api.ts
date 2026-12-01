type ApiOptions = Omit<RequestInit, 'body'> & {
  body?: unknown;
  token?: string | null;
};

type ApiErrorBody = {
  detail?: string | Array<{ msg: string }>;
};

const configured = import.meta.env.VITE_API_URL?.trim().replace(/\/+$/, '').replace(/\/api$/, '');
export const API_BASE: string = configured || '';

export function getToken(): string | null {
  return sessionStorage.getItem('gocity-token') || localStorage.getItem('gocity-token');
}

export function setToken(token: string | null, remember = true): void {
  sessionStorage.removeItem('gocity-token');
  localStorage.removeItem('gocity-token');
  if (token) (remember ? localStorage : sessionStorage).setItem('gocity-token', token);
}

export async function api<T = unknown>(path: string, { body, token = getToken(), headers, ...options }: ApiOptions = {}): Promise<T> {
  const requestHeaders = new Headers(headers);
  if (body !== undefined) requestHeaders.set('Content-Type', 'application/json');
  if (token) requestHeaders.set('Authorization', `Bearer ${token}`);
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    body: body === undefined ? undefined : JSON.stringify(body),
    headers: requestHeaders,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    const { detail } = (data || {}) as ApiErrorBody;
    const message = Array.isArray(detail) ? detail.map(item => item.msg).join('. ') : detail;
    throw Object.assign(new Error(message || 'GoCity could not reach the service. Try again.'), { status: response.status });
  }
  return data as T;
}

export function encodeFile(file: File, acceptPdf = false): Promise<{ media_type: string; data: string }> {
  return new Promise((resolve, reject) => {
    const formats = ['image/jpeg', 'image/png', ...(acceptPdf ? ['application/pdf'] : [])];
    if (!formats.includes(file.type) || file.size > 5 * 1024 * 1024) {
      reject(new Error(`Choose a JPEG or PNG${acceptPdf ? ' or PDF' : ''} under 5 MB.`));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => resolve({ media_type: file.type, data: String(reader.result).split(',')[1] });
    reader.onerror = () => reject(new Error('The file could not be read.'));
    reader.readAsDataURL(file);
  });
}

export async function downloadFile(id: number, name: string): Promise<void> {
  const response = await fetch(`${API_BASE}/api/private-files/${id}`, { headers: { Authorization: `Bearer ${getToken() || ''}` } });
  if (!response.ok) throw new Error('The file could not be opened.');
  const file = await response.blob();
  const extension = { 'image/jpeg': 'jpg', 'image/png': 'png', 'application/pdf': 'pdf' }[file.type] || 'bin';
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = `${name}.${extension}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
