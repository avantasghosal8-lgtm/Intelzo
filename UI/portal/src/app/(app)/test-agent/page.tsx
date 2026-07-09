"use client";

import { AlertTriangle, FlaskConical, PhoneCall } from "lucide-react";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { SessionPanel } from "@/components/test-agent/session-panel";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useTelephonyEndpoints } from "@/hooks/use-telephony-endpoints";
import { useTestAgentToken } from "@/hooks/use-test-agent-token";
import { ApiError } from "@/lib/api-client";

export default function TestAgentPage() {
  const { data: endpoints, isLoading } = useTelephonyEndpoints();
  const tokenMutation = useTestAgentToken();
  // Base UI's Select decides controlled-vs-uncontrolled from the first
  // render's value — starting at "" (not undefined) keeps it controlled
  // throughout, avoiding a "changing from uncontrolled to controlled" warning.
  const [endpointId, setEndpointId] = useState("");
  const [session, setSession] = useState<{ token: string; serverUrl: string } | null>(null);

  async function handleStart() {
    if (!endpointId) return;
    setSession(null);
    const resp = await tokenMutation.mutateAsync(endpointId);
    setSession({ token: resp.token, serverUrl: resp.livekit_url });
  }

  const notConfigured =
    tokenMutation.isError && tokenMutation.error instanceof ApiError && tokenMutation.error.status === 501;

  return (
    <div className="max-w-xl space-y-6">
      <PageHeader
        title="Test your agent"
        description="Start a live session against one of your endpoints, the same way a caller would connect."
      />

      <div className="rounded-xl border bg-card p-4">
        {isLoading || !endpoints ? (
          <Skeleton className="h-9 w-full" />
        ) : (
          <div className="flex gap-2">
            <Select value={endpointId} onValueChange={(v) => setEndpointId(v ?? "")}>
              <SelectTrigger className="flex-1">
                <SelectValue placeholder="Choose an endpoint" />
              </SelectTrigger>
              <SelectContent>
                {endpoints.map((ep) => (
                  <SelectItem key={ep.id} value={ep.id}>
                    {ep.address} ({ep.kind})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button onClick={handleStart} disabled={!endpointId || tokenMutation.isPending}>
              <PhoneCall data-icon="inline-start" />
              {tokenMutation.isPending ? "Connecting…" : "Start test call"}
            </Button>
          </div>
        )}
      </div>

      {notConfigured && (
        <div className="flex items-start gap-2.5 rounded-xl border border-dashed p-4">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />
          <p className="text-sm text-muted-foreground">
            <span className="font-medium text-foreground">LiveKit isn&apos;t configured</span> for
            this deployment yet, so a live session can&apos;t connect — the token request itself
            succeeded up to that point. Set <code className="text-xs">LIVEKIT_URL</code>,{" "}
            <code className="text-xs">LIVEKIT_API_KEY</code> and{" "}
            <code className="text-xs">LIVEKIT_API_SECRET</code> in{" "}
            <code className="text-xs">Backend/api</code> once self-hosted LiveKit is running.
          </p>
        </div>
      )}

      {session ? (
        <SessionPanel
          token={session.token}
          serverUrl={session.serverUrl}
          onDisconnected={() => setSession(null)}
        />
      ) : (
        !notConfigured && (
          <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed p-10 text-center">
            <FlaskConical className="size-6 text-muted-foreground" />
            <p className="text-sm text-muted-foreground">
              Pick an endpoint and start a call to test your agent live.
            </p>
          </div>
        )
      )}
    </div>
  );
}
