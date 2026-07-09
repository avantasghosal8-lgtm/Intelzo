"use client";

import { useState } from "react";

import { FieldListEditor } from "@/components/fields/field-list-editor";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import type { FlowVariable, WorkflowSettings } from "@/types/api";

export function FlowSettingsDialog({
  open,
  onOpenChange,
  settings,
  variables,
  onSave,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  settings: WorkflowSettings;
  variables: FlowVariable[];
  onSave: (settings: WorkflowSettings, variables: FlowVariable[]) => void;
}) {
  const [localSettings, setLocalSettings] = useState(settings);
  const [localVars, setLocalVars] = useState(variables);

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        onOpenChange(v);
        if (v) {
          setLocalSettings(settings);
          setLocalVars(variables);
        }
      }}
    >
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Flow settings</DialogTitle>
        </DialogHeader>

        <Tabs defaultValue="settings">
          <TabsList>
            <TabsTrigger value="settings">Persona</TabsTrigger>
            <TabsTrigger value="variables">Variables ({localVars.length})</TabsTrigger>
          </TabsList>

          <TabsContent value="settings" className="space-y-4 pt-4">
            <div className="space-y-1.5">
              <Label>Persona prompt</Label>
              <Textarea
                rows={4}
                value={localSettings.persona_prompt}
                onChange={(e) => setLocalSettings((s) => ({ ...s, persona_prompt: e.target.value }))}
              />
              <p className="text-xs text-muted-foreground">
                Shared context for every conversation node — who the agent is, how it should sound.
                Supports <code>{"{{variable}}"}</code> templates.
              </p>
            </div>
            <div className="space-y-1.5">
              <Label>Max call duration (seconds)</Label>
              <Input
                type="number"
                min={30}
                value={localSettings.max_duration_seconds}
                onChange={(e) =>
                  setLocalSettings((s) => ({ ...s, max_duration_seconds: Number(e.target.value) || 600 }))
                }
              />
            </div>
            <div className="space-y-1.5">
              <Label>Success criteria</Label>
              <Textarea
                rows={2}
                placeholder="e.g. An appointment time was confirmed with the caller."
                value={localSettings.success_criteria}
                onChange={(e) => setLocalSettings((s) => ({ ...s, success_criteria: e.target.value }))}
              />
              <p className="text-xs text-muted-foreground">
                Used by call analysis (Phase 3.5) to score whether a call succeeded — not consumed yet.
              </p>
            </div>
          </TabsContent>

          <TabsContent value="variables" className="space-y-3 pt-4">
            <p className="text-xs text-muted-foreground">
              The intake form this flow fills in by voice — each field a conversation node can
              collect from the caller, plus what the call-detail page shows afterward. Build a
              reusable version of this on the <a href="/forms" className="underline">Forms page</a>{" "}
              to share it across flows.
            </p>
            <FieldListEditor fields={localVars} onChange={setLocalVars} addLabel="Add variable" />
          </TabsContent>
        </Tabs>

        <DialogFooter>
          <Button
            onClick={() => {
              onSave(localSettings, localVars.filter((v) => v.name.trim() !== ""));
              onOpenChange(false);
            }}
          >
            Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
