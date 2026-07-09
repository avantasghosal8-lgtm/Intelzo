"use client";

import "@livekit/components-styles";

import {
  LiveKitRoom,
  RoomAudioRenderer,
  useConnectionState,
  useIsSpeaking,
  useLocalParticipant,
  useTrackVolume,
} from "@livekit/components-react";
import type { LocalAudioTrack } from "livekit-client";
import { ConnectionState } from "livekit-client";
import { Mic, MicOff, PhoneOff } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// Deliberately not shared as a package with UI/embed's session page — small
// enough that duplicating it once isn't worth a shared internal package
// this session. Per the phase-3 plan: fully wired, but not live-testable
// until a self-hosted LiveKit server exists (LIVEKIT_URL/keys are blank by
// default — see Backend/api/app/settings.py).

const STATUS_LABEL: Record<ConnectionState, string> = {
  [ConnectionState.Connecting]: "Connecting…",
  [ConnectionState.Connected]: "Connected",
  [ConnectionState.Disconnected]: "Disconnected",
  [ConnectionState.Reconnecting]: "Reconnecting…",
  [ConnectionState.SignalReconnecting]: "Reconnecting…",
};

function MicRing() {
  const { isMicrophoneEnabled, microphoneTrack, localParticipant } = useLocalParticipant();
  const volume = useTrackVolume(microphoneTrack?.track as LocalAudioTrack | undefined);
  const speaking = useIsSpeaking(localParticipant);
  const scale = 1 + Math.min(volume, 1) * 0.35;

  return (
    <div className="relative flex size-20 items-center justify-center">
      <div
        className={cn(
          "absolute inset-0 rounded-full bg-primary/15 transition-transform duration-100",
          speaking && "bg-primary/25",
        )}
        style={{ transform: `scale(${scale})` }}
      />
      <div className="relative flex size-14 items-center justify-center rounded-full bg-primary/10 ring-1 ring-primary/20">
        {isMicrophoneEnabled ? (
          <Mic className="size-5 text-primary" />
        ) : (
          <MicOff className="size-5 text-muted-foreground" />
        )}
      </div>
    </div>
  );
}

function SessionBody({ onDisconnected }: { onDisconnected: () => void }) {
  const state = useConnectionState();
  const connected = state === ConnectionState.Connected;

  return (
    <div className="flex flex-col items-center gap-4 rounded-xl border bg-card p-6">
      <div className="flex items-center gap-1.5 text-xs font-medium">
        <span
          className={cn(
            "size-1.5 rounded-full",
            connected ? "bg-success" : "bg-warning animate-pulse",
          )}
        />
        <span className={connected ? "text-success" : "text-muted-foreground"}>
          {STATUS_LABEL[state]}
        </span>
      </div>

      <MicRing />

      <p className="text-center text-xs text-muted-foreground">
        {connected
          ? "Speak naturally — your agent is listening."
          : "Waiting for the agent to join the room…"}
      </p>

      <Button variant="outline" size="sm" onClick={onDisconnected}>
        <PhoneOff data-icon="inline-start" /> End test call
      </Button>
    </div>
  );
}

export function SessionPanel({
  token,
  serverUrl,
  onDisconnected,
}: {
  token: string;
  serverUrl: string;
  onDisconnected: () => void;
}) {
  return (
    <LiveKitRoom token={token} serverUrl={serverUrl} connect audio onDisconnected={onDisconnected}>
      <SessionBody onDisconnected={onDisconnected} />
      <RoomAudioRenderer />
    </LiveKitRoom>
  );
}
