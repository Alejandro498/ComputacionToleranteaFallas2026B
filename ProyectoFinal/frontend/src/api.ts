const API_BASE = import.meta.env.VITE_API_BASE ?? "/api";

export type Product = {
  id: number;
  sku: string;
  name: string;
  price: number;
  description: string;
};

export type Stock = {
  sku: string;
  quantity: number;
};

export type Order = {
  id: string;
  sku: string;
  quantity: number;
  customer_id: string;
  status: string;
  total: number;
  created_at: string;
};

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? JSON.stringify(body);
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, String(detail));
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export function login(username: string, password: string) {
  return request<{ access_token: string; token_type: string }>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function me(token: string) {
  return request<{ username: string; roles: string[] }>("/auth/me", {}, token);
}

export function listProducts() {
  return request<Product[]>("/catalog/products");
}

export function getProduct(sku: string) {
  return request<Product>(`/catalog/products/${encodeURIComponent(sku)}`);
}

export function getStock(sku: string) {
  return request<Stock>(`/inventory/stock/${encodeURIComponent(sku)}`);
}

export function createOrder(
  token: string,
  payload: { sku: string; quantity: number; customer_id: string },
) {
  return request<Order>(
    "/orders",
    { method: "POST", body: JSON.stringify(payload) },
    token,
  );
}

export function listOrders(token: string) {
  return request<Order[]>("/orders", {}, token);
}

export function getOrder(token: string, id: string) {
  return request<Order>(`/orders/${encodeURIComponent(id)}`, {}, token);
}

export function swatchIndex(sku: string): number {
  let hash = 0;
  for (let i = 0; i < sku.length; i += 1) {
    hash = (hash + sku.charCodeAt(i) * (i + 1)) % 6;
  }
  return hash;
}

export function formatMoney(value: number): string {
  return new Intl.NumberFormat("es-MX", {
    style: "currency",
    currency: "MXN",
  }).format(value);
}
