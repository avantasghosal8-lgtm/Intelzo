"use client";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import type { ConnectorInput } from "@/hooks/use-connectors";

// Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §3/§4):
// manual connection-setup fields for api_lookup / database connectors.
// These live in ConnectorEditorSheet's "Connection" tab, not in
// NewConnectorDialog — creating one of these types only asks for a name;
// the connection itself (paste a curl, or fill these in) happens after,
// once the connector has an id to save against.

export function ApiConnectionFields({
  form,
  onChange,
}: {
  form: ConnectorInput;
  onChange: (form: ConnectorInput) => void;
}) {
  const setConfig = (patch: Record<string, unknown>) => onChange({ ...form, config: { ...form.config, ...patch } });
  const setCreds = (patch: Record<string, unknown>) =>
    onChange({ ...form, credentials: { ...form.credentials, ...patch } });
  const authType = String(form.config.auth_type ?? "none");

  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-2">
          <Label>URL</Label>
          <Input
            placeholder="https://your-system.example.com/availability"
            value={String(form.config.url ?? "")}
            onChange={(e) => setConfig({ url: e.target.value })}
          />
        </div>
        <div className="space-y-2">
          <Label>Method</Label>
          <Select value={String(form.config.method ?? "GET")} onValueChange={(v) => v && setConfig({ method: v })}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="GET">GET</SelectItem>
              <SelectItem value="POST">POST</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>
      <div className="space-y-2">
        <Label>Authentication</Label>
        <Select value={authType} onValueChange={(v) => v && setConfig({ auth_type: v })}>
          <SelectTrigger>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="none">None</SelectItem>
            <SelectItem value="api_key">API key</SelectItem>
            <SelectItem value="bearer">Bearer token</SelectItem>
            <SelectItem value="basic">Basic auth</SelectItem>
            <SelectItem value="oauth2_client_credentials">OAuth2 (client credentials)</SelectItem>
          </SelectContent>
        </Select>
      </div>
      {authType === "api_key" && (
        <>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label>Send in</Label>
              <Select
                value={String(form.config.auth_in ?? "header")}
                onValueChange={(v) => v && setConfig({ auth_in: v })}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="header">Header</SelectItem>
                  <SelectItem value="query">Query param</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label>{form.config.auth_in === "query" ? "Param name" : "Header name"}</Label>
              <Input
                placeholder={form.config.auth_in === "query" ? "api_key" : "X-API-Key"}
                value={String(form.config.auth_header ?? "")}
                onChange={(e) => setConfig({ auth_header: e.target.value })}
              />
            </div>
          </div>
          <div className="space-y-2">
            <Label>API key</Label>
            <Input
              type="password"
              placeholder="Leave blank to keep the current value"
              onChange={(e) => setCreds({ api_key: e.target.value })}
            />
          </div>
        </>
      )}
      {authType === "bearer" && (
        <div className="space-y-2">
          <Label>Bearer token</Label>
          <Input
            type="password"
            placeholder="Leave blank to keep the current value"
            onChange={(e) => setCreds({ token: e.target.value })}
          />
        </div>
      )}
      {authType === "basic" && (
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-2">
            <Label>Username</Label>
            <Input onChange={(e) => setCreds({ username: e.target.value })} />
          </div>
          <div className="space-y-2">
            <Label>Password</Label>
            <Input
              type="password"
              placeholder="Leave blank to keep the current value"
              onChange={(e) => setCreds({ password: e.target.value })}
            />
          </div>
        </div>
      )}
      {authType === "oauth2_client_credentials" && (
        <>
          <div className="space-y-2">
            <Label>Token URL</Label>
            <Input
              placeholder="https://auth.example.com/oauth/token"
              value={String((form.config.auth as Record<string, unknown> | undefined)?.token_url ?? "")}
              onChange={(e) =>
                setConfig({
                  auth: { ...(form.config.auth as object), type: "oauth2_client_credentials", token_url: e.target.value },
                })
              }
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label>Client ID</Label>
              <Input onChange={(e) => setCreds({ client_id: e.target.value })} />
            </div>
            <div className="space-y-2">
              <Label>Client secret</Label>
              <Input
                type="password"
                placeholder="Leave blank to keep the current value"
                onChange={(e) => setCreds({ client_secret: e.target.value })}
              />
            </div>
          </div>
        </>
      )}
    </>
  );
}

const DB_PROVIDERS = [
  { value: "postgres", label: "PostgreSQL" },
  { value: "mysql", label: "MySQL" },
];

export function DatabaseConnectionFields({
  form,
  onChange,
}: {
  form: ConnectorInput;
  onChange: (form: ConnectorInput) => void;
}) {
  const setConfig = (patch: Record<string, unknown>) => onChange({ ...form, config: { ...form.config, ...patch } });
  const setCreds = (patch: Record<string, unknown>) =>
    onChange({ ...form, credentials: { ...form.credentials, ...patch } });

  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-2">
          <Label>Provider</Label>
          <Select value={String(form.config.provider ?? "postgres")} onValueChange={(v) => v && setConfig({ provider: v })}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {DB_PROVIDERS.map((p) => (
                <SelectItem key={p.value} value={p.value}>
                  {p.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-2">
          <Label>Port</Label>
          <Input
            type="number"
            placeholder={form.config.provider === "mysql" ? "3306" : "5432"}
            value={String(form.config.port ?? "")}
            onChange={(e) => setConfig({ port: Number(e.target.value) })}
          />
        </div>
      </div>
      <div className="space-y-2">
        <Label>Host</Label>
        <Input
          placeholder="db.yourbusiness.internal"
          value={String(form.config.host ?? "")}
          onChange={(e) => setConfig({ host: e.target.value })}
        />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-2">
          <Label>Database name</Label>
          <Input value={String(form.config.database ?? "")} onChange={(e) => setConfig({ database: e.target.value })} />
        </div>
        <div className="space-y-2">
          <Label>Username</Label>
          <Input value={String(form.config.username ?? "")} onChange={(e) => setConfig({ username: e.target.value })} />
        </div>
      </div>
      <div className="space-y-2">
        <Label>Password</Label>
        <Input
          type="password"
          placeholder="Leave blank to keep the current value"
          onChange={(e) => setCreds({ password: e.target.value })}
        />
      </div>
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2">
          <Switch
            checked={form.config.read_only !== false}
            onCheckedChange={(checked) => setConfig({ read_only: checked === true })}
          />
          <Label className="text-xs font-normal text-muted-foreground">Read-only session</Label>
        </div>
        <div className="flex items-center gap-2">
          <Switch
            checked={form.config.allow_writes === true}
            onCheckedChange={(checked) => setConfig({ allow_writes: checked === true })}
          />
          <Label className="text-xs font-normal text-muted-foreground">Allow write queries</Label>
        </div>
      </div>
    </>
  );
}
