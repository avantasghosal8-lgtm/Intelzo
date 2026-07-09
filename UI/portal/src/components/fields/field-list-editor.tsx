"use client";

import { Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import type { FlowVariable } from "@/types/api";

// Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §5c):
// shared between the Forms page's field builder and Flow Studio's
// per-flow variable editor (flow-settings-dialog.tsx) — one implementation
// of "what a typed field looks like", not two drifting copies. The 10
// FlowVariableType options and the confirm/min/max/pattern/allow_past/
// allow_future knobs below mirror packages/schemas's FlowVariable exactly.

const CHOICE_TYPES = new Set(["select", "multiselect"]);
const DATE_LIKE_TYPES = new Set(["date", "datetime"]);

export function emptyField(): FlowVariable {
  return {
    name: "",
    type: "string",
    label: "",
    description: "",
    required: false,
    options: [],
    confirm: false,
    min: null,
    max: null,
    pattern: "",
    allow_past: true,
    allow_future: true,
  };
}

export function FieldListEditor({
  fields,
  onChange,
  addLabel = "Add field",
}: {
  fields: FlowVariable[];
  onChange: (fields: FlowVariable[]) => void;
  addLabel?: string;
}) {
  function update(i: number, patch: Partial<FlowVariable>) {
    onChange(fields.map((f, idx) => (idx === i ? { ...f, ...patch } : f)));
  }
  function remove(i: number) {
    onChange(fields.filter((_, idx) => idx !== i));
  }

  return (
    <div className="space-y-3">
      {fields.map((v, i) => {
        const isChoice = CHOICE_TYPES.has(v.type);
        const isDateLike = DATE_LIKE_TYPES.has(v.type);
        const isNumber = v.type === "number";
        const isString = v.type === "string";
        return (
          <div key={i} className="space-y-2 rounded-lg border p-2.5">
            <div className="flex items-center gap-2">
              <Input
                className="font-mono"
                placeholder="field_name"
                value={v.name}
                onChange={(e) => update(i, { name: e.target.value })}
              />
              <Select value={v.type} onValueChange={(t) => t && update(i, { type: t as FlowVariable["type"] })}>
                <SelectTrigger size="sm" className="w-36 shrink-0">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="string">Text</SelectItem>
                  <SelectItem value="number">Number</SelectItem>
                  <SelectItem value="boolean">Yes/no</SelectItem>
                  <SelectItem value="select">Single choice</SelectItem>
                  <SelectItem value="multiselect">Multiple choice</SelectItem>
                  <SelectItem value="date">Date</SelectItem>
                  <SelectItem value="time">Time</SelectItem>
                  <SelectItem value="datetime">Date &amp; time</SelectItem>
                  <SelectItem value="email">Email</SelectItem>
                  <SelectItem value="phone">Phone</SelectItem>
                </SelectContent>
              </Select>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-label="Remove field"
                onClick={() => remove(i)}
              >
                <Trash2 />
              </Button>
            </div>
            <Input
              placeholder="Display label (shown wherever captured data is reviewed)"
              value={v.label}
              onChange={(e) => update(i, { label: e.target.value })}
            />
            <Input
              placeholder="Description (shown to whoever's editing this)"
              value={v.description}
              onChange={(e) => update(i, { description: e.target.value })}
            />
            {isChoice && (
              <div className="space-y-1.5">
                <Label className="text-xs font-normal text-muted-foreground">Options (one per line)</Label>
                <Textarea
                  rows={3}
                  placeholder={"beginner\nintermediate\nadvanced"}
                  value={v.options.join("\n")}
                  onChange={(e) =>
                    update(i, { options: e.target.value.split("\n").map((o) => o.trim()).filter(Boolean) })
                  }
                />
              </div>
            )}
            {isNumber && (
              <div className="grid grid-cols-2 gap-2">
                <div className="space-y-1">
                  <Label className="text-xs font-normal text-muted-foreground">Min (optional)</Label>
                  <Input
                    type="number"
                    value={v.min ?? ""}
                    onChange={(e) => update(i, { min: e.target.value === "" ? null : Number(e.target.value) })}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs font-normal text-muted-foreground">Max (optional)</Label>
                  <Input
                    type="number"
                    value={v.max ?? ""}
                    onChange={(e) => update(i, { max: e.target.value === "" ? null : Number(e.target.value) })}
                  />
                </div>
              </div>
            )}
            {isString && (
              <div className="space-y-1">
                <Label className="text-xs font-normal text-muted-foreground">Regex pattern (optional)</Label>
                <Input
                  className="font-mono"
                  placeholder={String.raw`e.g. \d{6} for a 6-digit PIN`}
                  value={v.pattern ?? ""}
                  onChange={(e) => update(i, { pattern: e.target.value })}
                />
              </div>
            )}
            {isDateLike && (
              <div className="flex items-center gap-4">
                <div className="flex items-center gap-2">
                  <Switch
                    checked={v.allow_past ?? true}
                    onCheckedChange={(checked) => update(i, { allow_past: checked === true })}
                  />
                  <Label className="text-xs font-normal text-muted-foreground">Allow past</Label>
                </div>
                <div className="flex items-center gap-2">
                  <Switch
                    checked={v.allow_future ?? true}
                    onCheckedChange={(checked) => update(i, { allow_future: checked === true })}
                  />
                  <Label className="text-xs font-normal text-muted-foreground">Allow future</Label>
                </div>
              </div>
            )}
            <div className="flex items-center gap-4">
              <div className="flex items-center gap-2">
                <Switch
                  checked={v.required}
                  onCheckedChange={(checked) => update(i, { required: checked === true })}
                />
                <Label className="text-xs font-normal text-muted-foreground">Required</Label>
              </div>
              <div className="flex items-center gap-2">
                <Switch
                  checked={v.confirm ?? false}
                  onCheckedChange={(checked) => update(i, { confirm: checked === true })}
                />
                <Label
                  className="text-xs font-normal text-muted-foreground"
                  title="Read the value back to the caller and get a yes before accepting it"
                >
                  Confirm with caller
                </Label>
              </div>
            </div>
          </div>
        );
      })}
      <Button type="button" variant="outline" size="sm" onClick={() => onChange([...fields, emptyField()])}>
        <Plus data-icon="inline-start" /> {addLabel}
      </Button>
    </div>
  );
}
