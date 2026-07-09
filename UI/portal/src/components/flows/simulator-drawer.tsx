"use client";

import { Bot, RotateCcw, Send, User } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useSimulateCallFlow } from "@/hooks/use-call-flows";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

interface ChatMessage {
  role: "agent" | "user";
  text: string;
}

export function SimulatorDrawer({
  open,
  onOpenChange,
  callFlowId,
  onNodeChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  callFlowId: string;
  onNodeChange: (nodeId: string | null) => void;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [done, setDone] = useState(false);
  const [notConfigured, setNotConfigured] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const simulate = useSimulateCallFlow();
  const scrollRef = useRef<HTMLDivElement>(null);
  const startedRef = useRef(false);

  function reset() {
    setMessages([]);
    setSessionId(null);
    setDone(false);
    setNotConfigured(false);
    setErrorMsg(null);
    onNodeChange(null);
    startedRef.current = false;
  }

  async function start() {
    if (startedRef.current) return;
    startedRef.current = true;
    try {
      const resp = await simulate.mutateAsync({ callFlowId, sessionId: null, message: null });
      setSessionId(resp.session_id);
      setMessages([{ role: "agent", text: resp.reply }]);
      setDone(resp.done);
      onNodeChange(resp.current_node);
    } catch (err) {
      if (err instanceof ApiError && err.status === 501) setNotConfigured(true);
      else setErrorMsg(err instanceof Error ? err.message : "Failed to start simulation");
    }
  }

  useEffect(() => {
    if (open) start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  async function send() {
    const text = input.trim();
    if (!text || !sessionId || done) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text }]);
    try {
      const resp = await simulate.mutateAsync({ callFlowId, sessionId, message: text });
      setMessages((m) => [...m, { role: "agent", text: resp.reply }]);
      setDone(resp.done);
      onNodeChange(resp.current_node);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  return (
    <Sheet
      open={open}
      onOpenChange={(v) => {
        onOpenChange(v);
        if (!v) reset();
      }}
    >
      <SheetContent side="right" className="flex w-full flex-col gap-0 sm:max-w-md">
        <SheetHeader className="border-b">
          <SheetTitle>Test in text</SheetTitle>
          <SheetDescription>
            Talks to the real flow engine — no voice infra needed to try it out.
          </SheetDescription>
        </SheetHeader>

        {notConfigured ? (
          <div className="flex-1 p-4">
            <div className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
              Sarvam LLM isn&apos;t configured for this deployment yet, so the simulator can&apos;t run.
              Set <code className="text-xs">SARVAM_API_KEY</code> in{" "}
              <code className="text-xs">Backend/api/.env.local</code> to enable it.
            </div>
          </div>
        ) : (
          <>
            <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto p-4">
              {messages.map((m, i) => (
                <div key={i} className={cn("flex gap-2", m.role === "user" && "flex-row-reverse")}>
                  <span
                    className={cn(
                      "mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full",
                      m.role === "agent" ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground",
                    )}
                  >
                    {m.role === "agent" ? <Bot className="size-3.5" /> : <User className="size-3.5" />}
                  </span>
                  <div
                    className={cn(
                      "max-w-[80%] whitespace-pre-line rounded-2xl px-3 py-2 text-sm leading-relaxed",
                      m.role === "agent" ? "rounded-tl-sm bg-muted" : "rounded-tr-sm bg-primary/10 dark:bg-primary/15",
                    )}
                  >
                    {m.text}
                  </div>
                </div>
              ))}
              {simulate.isPending && <Skeleton className="h-10 w-2/3" />}
              {errorMsg && <p className="text-xs text-destructive">{errorMsg}</p>}
              {done && (
                <div className="rounded-lg border border-dashed p-2.5 text-center text-xs text-muted-foreground">
                  Simulation ended.
                </div>
              )}
            </div>

            <div className="flex items-center gap-2 border-t p-3">
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label="Restart"
                onClick={() => {
                  reset();
                  start();
                }}
              >
                <RotateCcw />
              </Button>
              <Input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") send();
                }}
                placeholder={done ? "Simulation ended — restart to try again" : "Type a message…"}
                disabled={done || simulate.isPending || !sessionId}
              />
              <Button
                size="icon-sm"
                aria-label="Send"
                onClick={send}
                disabled={done || simulate.isPending || !input.trim()}
              >
                <Send />
              </Button>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
