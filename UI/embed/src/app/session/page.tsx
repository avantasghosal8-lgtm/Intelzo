"use client";

import "@livekit/components-styles";

import { LiveKitRoom, RoomAudioRenderer, useConnectionState } from "@livekit/components-react";
import { useEffect, useState } from "react";

interface EmbedToken {
  livekit_url: string;
  token: string;
  room: string;
}

// The iframe content behind public/widget.js's floating button. Receives
// its LiveKit token via postMessage (not a URL query string — see
// widget.js's comment on why) after announcing readiness to the parent.
//
// Structurally complete, not live-connectable this session: no self-hosted
// LiveKit server exists yet, same expected status as the portal's
// /test-agent page.
function ConnectionStatus() {
  const state = useConnectionState();
  return <p className="text-sm text-white/80">Connection: {state}</p>;
}

export default function SessionPage() {
  const [token, setToken] = useState<EmbedToken | null>(null);

  useEffect(() => {
    function onMessage(event: MessageEvent) {
      if (event.source !== window.parent) return;
      const data = event.data as { type?: string; payload?: EmbedToken };
      if (data?.type === "intelzo:token" && data.payload) {
        setToken(data.payload);
      }
    }
    window.addEventListener("message", onMessage);
    window.parent.postMessage({ type: "intelzo:ready" }, "*");
    return () => window.removeEventListener("message", onMessage);
  }, []);

  function handleDisconnected() {
    window.parent.postMessage({ type: "intelzo:disconnected" }, "*");
  }

  if (!token) {
    return (
      <div className="flex h-screen items-center justify-center bg-neutral-900 text-sm text-white/70">
        Waiting for session token…
      </div>
    );
  }

  return (
    <LiveKitRoom
      token={token.token}
      serverUrl={token.livekit_url}
      connect
      audio
      onDisconnected={handleDisconnected}
      className="flex h-screen flex-col justify-between bg-neutral-900 p-4 text-white"
    >
      <div className="text-sm font-medium">Talk to us</div>
      <ConnectionStatus />
      <RoomAudioRenderer />
    </LiveKitRoom>
  );
}
