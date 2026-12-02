import type {
  ApiErrorBody,
  Edge,
  Entity,
  EntityUpdate,
  GraphSnapshot,
  HealthResponse,
  Investigation,
  JsonProperties,
  PluginList,
  SettingsList,
  TransformRun,
  TransformRunAccepted,
} from "./types";

/** One failed API call, carrying the server's stable error code. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, body: ApiErrorBody | null, fallback: string) {
    super(body?.message ?? fallback);
    this.name = "ApiError";
    this.status = status;
    this.code = body?.code ?? "unknown_error";
    this.details = (body?.details ?? {}) as Record<string, unknown>;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: {
        ...(init?.body === undefined ? {} : { "Content-Type": "application/json" }),
        ...init?.headers,
      },
    });
  } catch (cause) {
    throw new ApiError(0, null, cause instanceof Error ? cause.message : "backend unreachable");
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  const payload: unknown = text === "" ? null : safeParse(text);

  if (!response.ok) {
    const body = isErrorBody(payload) ? payload : null;
    throw new ApiError(response.status, body, `request failed with HTTP ${response.status}`);
  }

  return payload as T;
}

function safeParse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function isErrorBody(value: unknown): value is ApiErrorBody {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as { code?: unknown }).code === "string" &&
    typeof (value as { message?: unknown }).message === "string"
  );
}

export function fetchHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/api/health");
}

export function listInvestigations(): Promise<Investigation[]> {
  return request<Investigation[]>("/api/investigations");
}

export function createInvestigation(title: string): Promise<Investigation> {
  return request<Investigation>("/api/investigations", {
    method: "POST",
    body: JSON.stringify({ title }),
  });
}

export function renameInvestigation(id: string, title: string): Promise<Investigation> {
  return request<Investigation>(`/api/investigations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export function deleteInvestigation(id: string): Promise<void> {
  return request<void>(`/api/investigations/${id}`, { method: "DELETE" });
}

export function fetchGraph(investigationId: string): Promise<GraphSnapshot> {
  return request<GraphSnapshot>(`/api/investigations/${investigationId}/graph`);
}

export function addEntity(
  investigationId: string,
  body: { type: string; value: string; properties?: JsonProperties },
): Promise<Entity> {
  return request<Entity>(`/api/investigations/${investigationId}/entities`, {
    method: "POST",
    body: JSON.stringify({ type: body.type, value: body.value, properties: body.properties ?? {} }),
  });
}

export function deleteEntity(entityId: string): Promise<void> {
  return request<void>(`/api/entities/${entityId}`, { method: "DELETE" });
}

export function renameEntity(entityId: string, value: string): Promise<Entity> {
  return updateEntity(entityId, { value });
}

export function updateEntity(
  entityId: string,
  body: EntityUpdate,
): Promise<Entity> {
  return request<Entity>(`/api/entities/${entityId}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function addEdge(
  investigationId: string,
  body: { source_id: string; target_id: string; label: string; properties?: JsonProperties },
): Promise<Edge> {
  return request<Edge>(`/api/investigations/${investigationId}/edges`, {
    method: "POST",
    body: JSON.stringify({
      source_id: body.source_id,
      target_id: body.target_id,
      label: body.label,
      properties: body.properties ?? {},
    }),
  });
}

export function deleteEdge(edgeId: string): Promise<void> {
  return request<void>(`/api/edges/${edgeId}`, { method: "DELETE" });
}

/** Read the plugin registry as the server last built it. */
export function listPlugins(): Promise<PluginList> {
  return request<PluginList>("/api/plugins");
}

/** Rescan plugin folders on the server and return the fresh registry. */
export function refreshPlugins(): Promise<PluginList> {
  return request<PluginList>("/api/plugins/refresh", { method: "POST" });
}

export function startTransformRun(body: {
  investigation_id: string;
  entity_id: string;
  transform_id: string;
}): Promise<TransformRunAccepted> {
  return request<TransformRunAccepted>("/api/transform-runs", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchTransformRun(runId: string, signal?: AbortSignal): Promise<TransformRun> {
  return request<TransformRun>(`/api/transform-runs/${runId}`, { signal });
}

export function listSettings(): Promise<SettingsList> {
  return request<SettingsList>("/api/settings");
}

export function putSetting(settingId: string, value: string): Promise<void> {
  return request<void>(`/api/settings/${encodeURIComponent(settingId)}`, {
    method: "PUT",
    body: JSON.stringify({ value }),
  });
}

export function deleteSetting(settingId: string): Promise<void> {
  return request<void>(`/api/settings/${encodeURIComponent(settingId)}`, { method: "DELETE" });
}
