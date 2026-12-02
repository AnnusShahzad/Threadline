/** Wire types of the local Threadline HTTP API. */

export type HealthResponse = {
  status: string;
  database: string;
};

export type Investigation = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export type JsonProperties = Record<string, JsonValue>;

export type Entity = {
  id: string;
  investigation_id: string;
  type: string;
  value: string;
  properties: JsonProperties;
  created_at: string;
};

export type EntityUpdate = {
  value?: string;
  properties?: JsonProperties;
};

export type Edge = {
  id: string;
  investigation_id: string;
  source_id: string;
  target_id: string;
  label: string;
  properties: JsonProperties;
  transform: string | null;
  created_at: string;
};

export type Observation = {
  id: string;
  run_id: string;
  entity_id: string | null;
  edge_id: string | null;
  properties: JsonProperties;
};

export type GraphSnapshot = {
  investigation_id: string;
  entities: Entity[];
  edges: Edge[];
  observations: Observation[];
};

export type PropertySpec = {
  key: string;
  label: string;
  data_type: string;
};

export type EntityType = {
  type_id: string;
  label: string;
  category: string;
  icon: string;
  property_specs: PropertySpec[];
};

export type TransformDescriptor = {
  transform_id: string;
  label: string;
  source_id: string;
  input_type_ids: string[];
  output_type_ids: string[];
  timeout_seconds: number;
  settings: string[];
};

export type SettingDescriptor = {
  setting_id: string;
  label: string;
  required: boolean;
  secret: boolean;
  configured: boolean;
};

export type PluginDescriptor = {
  id: string;
  name: string;
  version: string;
  enabled: boolean;
  reason: string | null;
  command: string[];
  entities: EntityType[];
  transforms: TransformDescriptor[];
  settings: SettingDescriptor[];
  missing_settings: string[];
};

export type PluginList = {
  plugins: PluginDescriptor[];
  entity_types: EntityType[];
};

export type TransformRunAccepted = {
  run_id: string;
  status: string;
};

export type TransformRun = {
  id: string;
  investigation_id: string;
  plugin_id: string;
  transform_id: string;
  status: "queued" | "running" | "succeeded" | "failed";
  entity_count: number;
  edge_count: number;
  error_code: string | null;
  error_message: string | null;
  log: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export type SettingsList = {
  settings: SettingDescriptor[];
  available: boolean;
  error: string | null;
};

export type ApiErrorBody = {
  code: string;
  message: string;
  details: Record<string, JsonValue>;
};
