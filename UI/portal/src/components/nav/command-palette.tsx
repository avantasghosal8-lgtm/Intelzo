"use client";

import { useQuery } from "@tanstack/react-query";
import { AudioLines, Cable, Code2, Monitor, Moon, Plus, Sun, Workflow } from "lucide-react";
import { useTheme } from "next-themes";
import { useRouter } from "next/navigation";
import { useCallback } from "react";
import { toast } from "sonner";

import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut,
} from "@/components/ui/command";
import { api } from "@/lib/api-client";
import { hasRole } from "@/lib/roles";
import type { CallFlow, TelephonyEndpoint, VoiceConfig } from "@/types/api";

import { NAV_ITEMS } from "./nav-items";
import { useRole } from "./role-context";

const EMBED_BASE = process.env.NEXT_PUBLIC_EMBED_WIDGET_BASE_URL ?? "http://localhost:3200";

export function CommandPalette({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const router = useRouter();
  const role = useRole();
  const { setTheme } = useTheme();
  const isAdmin = hasRole(role, "admin");

  // Entity search data is only fetched while the palette is open, and only
  // for roles the backend would allow anyway.
  const { data: flows } = useQuery({
    queryKey: ["call-flows"],
    queryFn: () => api.get<CallFlow[]>("/call-flows"),
    enabled: open && isAdmin,
  });
  const { data: endpoints } = useQuery({
    queryKey: ["telephony-endpoints"],
    queryFn: () => api.get<TelephonyEndpoint[]>("/telephony-endpoints"),
    enabled: open && isAdmin,
  });
  const { data: voiceConfigs } = useQuery({
    queryKey: ["voice-configs"],
    queryFn: () => api.get<VoiceConfig[]>("/voice-configs"),
    enabled: open && isAdmin,
  });

  const run = useCallback(
    (fn: () => void) => {
      onOpenChange(false);
      fn();
    },
    [onOpenChange],
  );

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} className="sm:max-w-lg">
      {/* CommandDialog only renders the Dialog chrome — cmdk's <Command> is
          the actual context provider CommandInput/List/Item read from, and
          must wrap them directly or those components crash on mount. */}
      <Command>
        <CommandInput placeholder="Search pages, flows, endpoints…" />
        <CommandList>
          <CommandEmpty>No results found.</CommandEmpty>

          <CommandGroup heading="Go to">
            {NAV_ITEMS.filter((item) => hasRole(role, item.minRole)).map((item) => (
              <CommandItem
                key={item.href}
                value={`go ${item.label}`}
                onSelect={() => run(() => router.push(item.href))}
              >
                <item.icon />
                {item.label}
                {item.shortcut && <CommandShortcut>G {item.shortcut.toUpperCase()}</CommandShortcut>}
              </CommandItem>
            ))}
          </CommandGroup>

          {isAdmin && (
            <>
              <CommandSeparator />
              <CommandGroup heading="Actions">
                <CommandItem
                  value="create new flow"
                  onSelect={() => run(() => router.push("/flows?new=1"))}
                >
                  <Plus />
                  Create new flow
                </CommandItem>
              </CommandGroup>
            </>
          )}

          {isAdmin && flows && flows.length > 0 && (
            <>
              <CommandSeparator />
              <CommandGroup heading="Flows">
                {flows.slice(0, 6).map((flow) => (
                  <CommandItem
                    key={flow.id}
                    value={`flow ${flow.name} v${flow.version}`}
                    onSelect={() => run(() => router.push(`/flows/${flow.id}`))}
                  >
                    <Workflow />
                    {flow.name}
                    <CommandShortcut className="tracking-normal">
                      v{flow.version} · {flow.status}
                    </CommandShortcut>
                  </CommandItem>
                ))}
              </CommandGroup>
            </>
          )}

          {isAdmin && endpoints && endpoints.length > 0 && (
            <>
              <CommandSeparator />
              <CommandGroup heading="Endpoints">
                {endpoints.slice(0, 6).map((ep) => (
                  <CommandItem
                    key={ep.id}
                    value={`endpoint ${ep.address} ${ep.kind}`}
                    onSelect={() => run(() => router.push("/endpoints"))}
                  >
                    <Cable />
                    {ep.address}
                    <CommandShortcut className="tracking-normal">{ep.kind}</CommandShortcut>
                  </CommandItem>
                ))}
                {endpoints
                  .filter((ep) => ep.kind === "web_embed")
                  .slice(0, 3)
                  .map((ep) => (
                    <CommandItem
                      key={`snippet-${ep.id}`}
                      value={`copy embed snippet ${ep.address}`}
                      onSelect={() =>
                        run(async () => {
                          const snippet = `<script src="${EMBED_BASE}/widget.js" data-intelzo-key="${ep.address}"></script>`;
                          await navigator.clipboard.writeText(snippet);
                          toast.success(`Embed snippet for ${ep.address} copied`);
                        })
                      }
                    >
                      <Code2 />
                      Copy embed snippet · {ep.address}
                    </CommandItem>
                  ))}
              </CommandGroup>
            </>
          )}

          {isAdmin && voiceConfigs && voiceConfigs.length > 0 && (
            <>
              <CommandSeparator />
              <CommandGroup heading="Voice configs">
                {voiceConfigs.slice(0, 6).map((vc) => (
                  <CommandItem
                    key={vc.id}
                    value={`voice config ${vc.name} ${vc.language}`}
                    onSelect={() => run(() => router.push("/voice-settings"))}
                  >
                    <AudioLines />
                    {vc.name}
                    <CommandShortcut className="tracking-normal">{vc.language}</CommandShortcut>
                  </CommandItem>
                ))}
              </CommandGroup>
            </>
          )}

          <CommandSeparator />
          <CommandGroup heading="Theme">
            <CommandItem value="theme light" onSelect={() => run(() => setTheme("light"))}>
              <Sun /> Light
            </CommandItem>
            <CommandItem value="theme dark" onSelect={() => run(() => setTheme("dark"))}>
              <Moon /> Dark
            </CommandItem>
            <CommandItem value="theme system" onSelect={() => run(() => setTheme("system"))}>
              <Monitor /> System
            </CommandItem>
          </CommandGroup>
        </CommandList>
      </Command>
    </CommandDialog>
  );
}
