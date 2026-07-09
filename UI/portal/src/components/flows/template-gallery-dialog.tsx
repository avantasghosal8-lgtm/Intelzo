"use client";

import {
  CalendarClock,
  Dumbbell,
  Hotel,
  MessageSquareText,
  Scissors,
  Stethoscope,
  UtensilsCrossed,
  Workflow,
} from "lucide-react";
import { useState } from "react";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  appointmentBookingTemplate,
  chessAcademyTemplate,
  clinicTemplate,
  emptyWorkflowFlow,
  resortTemplate,
  restaurantTemplate,
  salonSpaTemplate,
} from "@/lib/flow-defaults";
import type { FlowJson } from "@/types/api";

interface Template {
  id: string;
  title: string;
  description: string;
  icon: typeof Workflow;
  flowJson: () => FlowJson;
}

const TEMPLATES: Template[] = [
  {
    id: "prompt",
    title: "Simple prompt agent",
    description: "One system prompt + greeting — today's default. Fastest to set up.",
    icon: MessageSquareText,
    flowJson: () => ({
      type: "prompt",
      system_prompt: "You are a helpful receptionist.",
      greeting: "Hello! How can I help you?",
    }),
  },
  {
    id: "booking",
    title: "Appointment Booking",
    description: "A ready-made workflow: greet, collect name, route by intent, book or hand off.",
    icon: CalendarClock,
    flowJson: appointmentBookingTemplate,
  },
  {
    id: "chess-academy",
    title: "Chess / sports academy",
    description: "Trial-class intake (age, skill level, preferred days) → seat check → book or FAQ.",
    icon: Dumbbell,
    flowJson: chessAcademyTemplate,
  },
  {
    id: "salon-spa",
    title: "Salon & spa",
    description: "Service + stylist intake → availability check → book or FAQ.",
    icon: Scissors,
    flowJson: salonSpaTemplate,
  },
  {
    id: "restaurant",
    title: "Restaurant reservation",
    description: "Party size + seating intake → table check → book or FAQ. Reservations, not order-taking.",
    icon: UtensilsCrossed,
    flowJson: restaurantTemplate,
  },
  {
    id: "resort",
    title: "Resort / boutique hotel",
    description: "Dates, occupancy, room type intake → real-time availability check → book or FAQ.",
    icon: Hotel,
    flowJson: resortTemplate,
  },
  {
    id: "clinic",
    title: "Clinic (non-emergency)",
    description: "Department + patient intake → slot check → book or FAQ. Routine booking only, not triage.",
    icon: Stethoscope,
    flowJson: clinicTemplate,
  },
  {
    id: "blank-workflow",
    title: "Blank workflow",
    description: "Start from just a start and end node, and build out the steps yourself.",
    icon: Workflow,
    flowJson: emptyWorkflowFlow,
  },
];

export function TemplateGalleryDialog({
  open,
  onOpenChange,
  onChoose,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onChoose: (name: string, flowJson: FlowJson) => void;
}) {
  const [pending, setPending] = useState<string | null>(null);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>New flow</DialogTitle>
          <DialogDescription>Start from a template, or build from scratch.</DialogDescription>
        </DialogHeader>
        <div className="grid max-h-[70vh] gap-2.5 overflow-y-auto sm:grid-cols-3">
          {TEMPLATES.map((t) => (
            <button
              key={t.id}
              type="button"
              disabled={pending !== null}
              onClick={() => {
                setPending(t.id);
                const name = t.id === "prompt" ? "New flow" : t.title;
                onChoose(name, t.flowJson());
              }}
              className="flex flex-col items-start gap-2 rounded-xl border p-3.5 text-left transition-all hover:border-ring/40 hover:shadow-sm disabled:opacity-60"
            >
              <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10">
                <t.icon className="size-4 text-primary" />
              </span>
              <span className="text-[13px] font-semibold">{t.title}</span>
              <span className="text-xs leading-snug text-muted-foreground">{t.description}</span>
            </button>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}
