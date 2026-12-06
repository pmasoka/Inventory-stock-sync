const API_URL = process.env.http://127.0.0.1:8000;

if (!API_URL) {
  throw new Error("http://127.0.0.1:8000 is not configured");
}

interface ApiOptions extends RequestInit {
  token?: string;
}

export async function apiRequest<T>(
  endpoint: string,
  options: ApiOptions = {}
): Promise<T> {
  const { token, headers, ...requestOptions } = options;

  const requestHeaders = new Headers(headers);

  if (requestOptions.body && !requestHeaders.has("Content-Type")) {
    requestHeaders.set("Content-Type", "application/json");
  }

  if (token) {
    requestHeaders.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_URL}${endpoint}`, {
    ...requestOptions,
    headers: requestHeaders,
    cache: "no-store",
  });

  const responseData = await response.json().catch(() => null);

  if (!response.ok) {
    const detail = responseData?.detail;

    const message = Array.isArray(detail)
      ? detail.map((item: { msg?: string }) => item.msg).join(", ")
      : detail || "Something went wrong";

    throw new Error(message);
  }

  return responseData as T;
}