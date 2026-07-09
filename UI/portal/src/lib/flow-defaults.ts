import type {
  ActionNode,
  ConversationNode,
  DecisionNode,
  DecisionWhen,
  EndNode,
  FlowEdge,
  FlowNode,
  FlowPosition,
  KnowledgeNode,
  LookupNode,
  StartNode,
  TransferNode,
  WorkflowFlowJson,
} from "@/types/api";

let idCounter = 0;

/** Short, human-scannable node ids — not UUIDs, since tenants read these in
 * decision-branch/fallback dropdowns. Collision-safe within one flow because
 * the counter + kind combination is checked against existing ids by the
 * caller (see `addNode` below). */
export function generateNodeId(kind: string, existing: Set<string>): string {
  let candidate = `${kind}_${++idCounter}`;
  while (existing.has(candidate)) {
    candidate = `${kind}_${++idCounter}`;
  }
  return candidate;
}

export function emptyWorkflowFlow(): WorkflowFlowJson {
  return {
    type: "workflow",
    settings: { persona_prompt: "You are a helpful assistant.", max_duration_seconds: 600, success_criteria: "" },
    variables: [],
    nodes: [
      { id: "start", kind: "start", greeting: "Hello! How can I help you?", position: { x: 0, y: 0 } },
      { id: "end", kind: "end", closing: "Thanks for calling, goodbye!", outcome_tag: "completed", position: { x: 0, y: 200 } },
    ],
    edges: [{ from: "start", to: "end" }],
  };
}

/** Appointment Booking template — matches Backend/api/scripts/seed.py's demo
 * workflow flow, so the portal's template gallery and the seeded example
 * stay in sync. */
export function appointmentBookingTemplate(): WorkflowFlowJson {
  return {
    type: "workflow",
    settings: {
      persona_prompt:
        "You are Riya, the appointment-booking assistant for {{tenant_name}}, a small business. Be warm, brief, and speak in short sentences suitable for being read aloud.",
      max_duration_seconds: 600,
      success_criteria: "An appointment time was confirmed with the caller.",
    },
    variables: [
      { name: "customer_name", type: "string", label: "Customer name", description: "Caller's full name", required: true, options: [] },
      { name: "preferred_time", type: "string", label: "Preferred time", description: "Caller's preferred appointment time", required: false, options: [] },
    ],
    nodes: [
      { id: "start", kind: "start", greeting: "Hi, thanks for calling {{tenant_name}}! I can help you book an appointment.", position: { x: 250, y: 0 } },
      { id: "collect_name", kind: "conversation", objective: "Find out what the caller needs and collect their name.", collect: ["customer_name"], position: { x: 250, y: 150 } },
      { id: "route", kind: "decision", branches: [{ when: { intent: "book_appointment" }, to: "booking" }, { when: "default", to: "faq" }], position: { x: 250, y: 300 } },
      { id: "booking", kind: "conversation", objective: "Ask the caller what time works for their appointment.", collect: ["preferred_time"], position: { x: 80, y: 450 } },
      { id: "faq", kind: "knowledge", collections: [], fallback: "end_faq", position: { x: 420, y: 450 } },
      { id: "end_booking", kind: "end", closing: "You're all set, {{customer_name}} — see you at {{preferred_time}}!", outcome_tag: "booked", position: { x: 80, y: 620 } },
      { id: "end_faq", kind: "end", closing: "Thanks {{customer_name}}, someone will follow up with you shortly.", outcome_tag: "faq_handled", position: { x: 420, y: 620 } },
    ],
    edges: [
      { from: "start", to: "collect_name" },
      { from: "collect_name", to: "route" },
      { from: "booking", to: "end_booking" },
    ],
  };
}

// -- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
// §7) vertical templates — five industries, one shared shape: a typed
// intake form → a real-time availability Lookup → a Decision routing on it
// → a Knowledge-grounded FAQ path → a calendar-invite Action. Connector ids
// are left blank (a tenant picks their own connector after choosing the
// template, in the node panel) — everything else is ready to publish as-is.
// Deliberately excludes the two harder problems flagged in the phase-7
// plan: open-ended repeating line items (real restaurant order-taking) and
// live transfer (clinic emergency escalation) — see the doc's §1 non-goals.

function calendarInviteAction(summaryTemplate: string): Record<string, unknown> {
  return {
    connector_id: "",
    to: "",
    subject: `Your booking at {{tenant_name}}`,
    body: "See the attached calendar invite.",
    calendar_invite: {
      summary: summaryTemplate,
      start: "{{appointment_start_iso}}",
      end: "{{appointment_end_iso}}",
      location: "{{tenant_name}}",
    },
  };
}

/** Chess / sports academy — trial-class booking. */
export function chessAcademyTemplate(): WorkflowFlowJson {
  return {
    type: "workflow",
    settings: {
      persona_prompt:
        "You are the trial-class booking assistant for {{tenant_name}}, a chess academy. Be warm and encouraging, especially with parents calling for their kids. Speak in short sentences suitable for being read aloud.",
      max_duration_seconds: 600,
      success_criteria: "A trial-class slot was confirmed with the caller.",
    },
    variables: [
      { name: "child_name", type: "string", label: "Child's name", description: "", required: true, options: [] },
      { name: "age", type: "number", label: "Age", description: "", required: false, options: [] },
      { name: "played_before", type: "boolean", label: "Played before?", description: "", required: false, options: [] },
      { name: "preferred_days", type: "multiselect", label: "Preferred days", description: "", required: false, options: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] },
      { name: "skill_level", type: "select", label: "Skill level", description: "", required: false, options: ["beginner", "intermediate", "advanced"] },
      { name: "slot_available", type: "boolean", label: "Slot available", description: "", required: false, options: [] },
    ],
    nodes: [
      { id: "start", kind: "start", greeting: "Hi, thanks for calling {{tenant_name}}! I can help book a trial chess class.", position: { x: 250, y: 0 } },
      { id: "collect_intake", kind: "conversation", objective: "Collect the child's name, age, whether they've played chess before, their skill level, and which days work best.", collect: ["child_name", "age", "played_before", "skill_level", "preferred_days"], position: { x: 250, y: 150 } },
      { id: "check_availability", kind: "lookup", connector_id: "", request_template: { days: "{{preferred_days}}", skill_level: "{{skill_level}}" }, response_mapping: { available: "slot_available" }, to: "route", on_error: "faq", timeout_seconds: 3, position: { x: 250, y: 300 } },
      { id: "route", kind: "decision", branches: [{ when: { var: "slot_available", eq: true }, to: "book" }, { when: "default", to: "faq" }], position: { x: 250, y: 450 } },
      { id: "book", kind: "action", action: calendarInviteAction("Chess trial class — {{child_name}}"), to: "end_booked", position: { x: 80, y: 600 } },
      { id: "faq", kind: "knowledge", collections: [], fallback: "end_faq", position: { x: 420, y: 600 } },
      { id: "end_booked", kind: "end", closing: "You're all set — see you on {{preferred_days}}! A calendar invite is on its way.", outcome_tag: "booked", position: { x: 80, y: 750 } },
      { id: "end_faq", kind: "end", closing: "Thanks! Someone from the academy will follow up shortly.", outcome_tag: "faq_handled", position: { x: 420, y: 750 } },
    ],
    edges: [
      { from: "start", to: "collect_intake" },
      { from: "collect_intake", to: "check_availability" },
    ],
  };
}

/** Salon & spa — service appointment booking. */
export function salonSpaTemplate(): WorkflowFlowJson {
  return {
    type: "workflow",
    settings: {
      persona_prompt:
        "You are the booking assistant for {{tenant_name}}, a salon & spa. Be warm and efficient. Speak in short sentences suitable for being read aloud.",
      max_duration_seconds: 600,
      success_criteria: "A service appointment was confirmed with the caller.",
    },
    variables: [
      { name: "customer_name", type: "string", label: "Name", description: "", required: true, options: [] },
      { name: "service", type: "select", label: "Service", description: "", required: false, options: ["haircut", "coloring", "manicure", "facial", "massage"] },
      { name: "stylist_preference", type: "select", label: "Stylist preference", description: "", required: false, options: ["any", "specific stylist"] },
      { name: "preferred_time", type: "string", label: "Preferred time", description: "", required: false, options: [] },
      { name: "first_visit", type: "boolean", label: "First visit?", description: "", required: false, options: [] },
      { name: "slot_available", type: "boolean", label: "Slot available", description: "", required: false, options: [] },
    ],
    nodes: [
      { id: "start", kind: "start", greeting: "Hi, thanks for calling {{tenant_name}}! I can help you book an appointment.", position: { x: 250, y: 0 } },
      { id: "collect_intake", kind: "conversation", objective: "Collect the caller's name, which service they want, stylist preference, preferred time, and whether it's their first visit.", collect: ["customer_name", "service", "stylist_preference", "preferred_time", "first_visit"], position: { x: 250, y: 150 } },
      { id: "check_availability", kind: "lookup", connector_id: "", request_template: { service: "{{service}}", stylist: "{{stylist_preference}}", time: "{{preferred_time}}" }, response_mapping: { available: "slot_available" }, to: "route", on_error: "faq", timeout_seconds: 3, position: { x: 250, y: 300 } },
      { id: "route", kind: "decision", branches: [{ when: { var: "slot_available", eq: true }, to: "book" }, { when: "default", to: "faq" }], position: { x: 250, y: 450 } },
      { id: "book", kind: "action", action: calendarInviteAction("{{service}} — {{customer_name}}"), to: "end_booked", position: { x: 80, y: 600 } },
      { id: "faq", kind: "knowledge", collections: [], fallback: "end_faq", position: { x: 420, y: 600 } },
      { id: "end_booked", kind: "end", closing: "Perfect, {{customer_name}} — you're booked at {{preferred_time}}! A calendar invite is on its way.", outcome_tag: "booked", position: { x: 80, y: 750 } },
      { id: "end_faq", kind: "end", closing: "Thanks {{customer_name}}, someone will follow up with you shortly.", outcome_tag: "faq_handled", position: { x: 420, y: 750 } },
    ],
    edges: [
      { from: "start", to: "collect_intake" },
      { from: "collect_intake", to: "check_availability" },
    ],
  };
}

/** Restaurant — table reservation (booking only, not order-taking — see
 * the phase-7 doc's non-goals). */
export function restaurantTemplate(): WorkflowFlowJson {
  return {
    type: "workflow",
    settings: {
      persona_prompt:
        "You are the reservations assistant for {{tenant_name}}, a restaurant. Be warm and brief. Speak in short sentences suitable for being read aloud.",
      max_duration_seconds: 600,
      success_criteria: "A table reservation was confirmed with the caller.",
    },
    variables: [
      { name: "customer_name", type: "string", label: "Name", description: "", required: true, options: [] },
      { name: "party_size", type: "number", label: "Party size", description: "", required: false, options: [] },
      { name: "reservation_time", type: "string", label: "Date/time", description: "", required: false, options: [] },
      { name: "seating", type: "select", label: "Seating", description: "", required: false, options: ["indoor", "outdoor", "any"] },
      { name: "dietary_notes", type: "multiselect", label: "Dietary notes", description: "", required: false, options: ["vegetarian", "vegan", "gluten-free", "nut allergy"] },
      { name: "table_available", type: "boolean", label: "Table available", description: "", required: false, options: [] },
    ],
    nodes: [
      { id: "start", kind: "start", greeting: "Hi, thanks for calling {{tenant_name}}! I can help you reserve a table.", position: { x: 250, y: 0 } },
      { id: "collect_intake", kind: "conversation", objective: "Collect the caller's name, party size, preferred date/time, seating preference, and any dietary notes.", collect: ["customer_name", "party_size", "reservation_time", "seating", "dietary_notes"], position: { x: 250, y: 150 } },
      { id: "check_availability", kind: "lookup", connector_id: "", request_template: { party_size: "{{party_size}}", time: "{{reservation_time}}", seating: "{{seating}}" }, response_mapping: { available: "table_available" }, to: "route", on_error: "faq", timeout_seconds: 3, position: { x: 250, y: 300 } },
      { id: "route", kind: "decision", branches: [{ when: { var: "table_available", eq: true }, to: "book" }, { when: "default", to: "faq" }], position: { x: 250, y: 450 } },
      { id: "book", kind: "action", action: calendarInviteAction("Table for {{party_size}} — {{customer_name}}"), to: "end_booked", position: { x: 80, y: 600 } },
      { id: "faq", kind: "knowledge", collections: [], fallback: "end_faq", position: { x: 420, y: 600 } },
      { id: "end_booked", kind: "end", closing: "You're all set, {{customer_name}} — see you at {{reservation_time}}!", outcome_tag: "booked", position: { x: 80, y: 750 } },
      { id: "end_faq", kind: "end", closing: "Thanks {{customer_name}}, someone will follow up with you shortly.", outcome_tag: "faq_handled", position: { x: 420, y: 750 } },
    ],
    edges: [
      { from: "start", to: "collect_intake" },
      { from: "collect_intake", to: "check_availability" },
    ],
  };
}

/** Resort / boutique hotel — room availability & booking enquiry. */
export function resortTemplate(): WorkflowFlowJson {
  return {
    type: "workflow",
    settings: {
      persona_prompt:
        "You are the reservations assistant for {{tenant_name}}, a resort. Be warm and attentive. Speak in short sentences suitable for being read aloud.",
      max_duration_seconds: 600,
      success_criteria: "A room booking enquiry was resolved — either booked or a clear next step given.",
    },
    variables: [
      { name: "customer_name", type: "string", label: "Name", description: "", required: true, options: [] },
      { name: "check_in_date", type: "string", label: "Check-in date", description: "", required: false, options: [] },
      { name: "check_out_date", type: "string", label: "Check-out date", description: "", required: false, options: [] },
      { name: "adults", type: "number", label: "Adults", description: "", required: false, options: [] },
      { name: "children", type: "number", label: "Children", description: "", required: false, options: [] },
      { name: "room_type", type: "select", label: "Room type", description: "", required: false, options: ["standard", "deluxe", "suite", "villa"] },
      { name: "add_ons", type: "multiselect", label: "Add-ons", description: "", required: false, options: ["airport pickup", "breakfast", "spa"] },
      { name: "room_available", type: "boolean", label: "Room available", description: "", required: false, options: [] },
    ],
    nodes: [
      { id: "start", kind: "start", greeting: "Hi, thanks for calling {{tenant_name}}! I can help you check room availability and book your stay.", position: { x: 250, y: 0 } },
      { id: "collect_intake", kind: "conversation", objective: "Collect the caller's name, check-in/out dates, number of adults and children, room type preference, and any add-ons.", collect: ["customer_name", "check_in_date", "check_out_date", "adults", "children", "room_type", "add_ons"], position: { x: 250, y: 150 } },
      { id: "check_availability", kind: "lookup", connector_id: "", request_template: { check_in: "{{check_in_date}}", check_out: "{{check_out_date}}", adults: "{{adults}}", children: "{{children}}", room_type: "{{room_type}}" }, response_mapping: { available: "room_available" }, to: "route", on_error: "faq", timeout_seconds: 3, position: { x: 250, y: 300 } },
      { id: "route", kind: "decision", branches: [{ when: { var: "room_available", eq: true }, to: "book" }, { when: "default", to: "faq" }], position: { x: 250, y: 450 } },
      { id: "book", kind: "action", action: calendarInviteAction("{{room_type}} stay — {{customer_name}}"), to: "end_booked", position: { x: 80, y: 600 } },
      { id: "faq", kind: "knowledge", collections: [], fallback: "end_faq", position: { x: 420, y: 600 } },
      { id: "end_booked", kind: "end", closing: "You're all set, {{customer_name}} — we'll see you on {{check_in_date}}! A calendar invite is on its way.", outcome_tag: "booked", position: { x: 80, y: 750 } },
      { id: "end_faq", kind: "end", closing: "Thanks {{customer_name}}, someone from our reservations team will follow up shortly.", outcome_tag: "faq_handled", position: { x: 420, y: 750 } },
    ],
    edges: [
      { from: "start", to: "collect_intake" },
      { from: "collect_intake", to: "check_availability" },
    ],
  };
}

/** Clinic — non-emergency appointment booking only. Deliberately does not
 * attempt symptom triage or emergency escalation — see the phase-7 doc's
 * non-goals (that needs live call transfer, a separate, harder problem). */
export function clinicTemplate(): WorkflowFlowJson {
  return {
    type: "workflow",
    settings: {
      persona_prompt:
        "You are the appointment-booking assistant for {{tenant_name}}, a clinic. This flow only handles routine, non-emergency appointment booking — if a caller describes anything urgent, calmly tell them to hang up and call emergency services or go to the nearest hospital. Speak in short sentences suitable for being read aloud.",
      max_duration_seconds: 600,
      success_criteria: "A non-emergency appointment was confirmed with the caller.",
    },
    variables: [
      { name: "patient_name", type: "string", label: "Patient name", description: "", required: true, options: [] },
      { name: "department", type: "select", label: "Department", description: "", required: false, options: ["general medicine", "pediatrics", "dental", "dermatology", "orthopedics"] },
      { name: "new_patient", type: "boolean", label: "New patient?", description: "", required: false, options: [] },
      { name: "has_insurance", type: "boolean", label: "Has insurance?", description: "", required: false, options: [] },
      { name: "preferred_slot", type: "string", label: "Preferred slot", description: "", required: false, options: [] },
      { name: "slot_available", type: "boolean", label: "Slot available", description: "", required: false, options: [] },
    ],
    nodes: [
      { id: "start", kind: "start", greeting: "Hi, thanks for calling {{tenant_name}}! I can help you book a routine appointment.", position: { x: 250, y: 0 } },
      { id: "collect_intake", kind: "conversation", objective: "Collect the patient's name, which department they need, whether they're a new patient, whether they have insurance, and their preferred time. If the caller describes anything urgent or an emergency, do not continue booking — tell them to call emergency services or go to the nearest hospital instead.", collect: ["patient_name", "department", "new_patient", "has_insurance", "preferred_slot"], position: { x: 250, y: 150 } },
      { id: "check_availability", kind: "lookup", connector_id: "", request_template: { department: "{{department}}", time: "{{preferred_slot}}" }, response_mapping: { available: "slot_available" }, to: "route", on_error: "faq", timeout_seconds: 3, position: { x: 250, y: 300 } },
      { id: "route", kind: "decision", branches: [{ when: { var: "slot_available", eq: true }, to: "book" }, { when: "default", to: "faq" }], position: { x: 250, y: 450 } },
      { id: "book", kind: "action", action: calendarInviteAction("{{department}} appointment — {{patient_name}}"), to: "end_booked", position: { x: 80, y: 600 } },
      { id: "faq", kind: "knowledge", collections: [], fallback: "end_faq", position: { x: 420, y: 600 } },
      { id: "end_booked", kind: "end", closing: "You're all set, {{patient_name}} — see you at {{preferred_slot}}! A calendar invite is on its way.", outcome_tag: "booked", position: { x: 80, y: 750 } },
      { id: "end_faq", kind: "end", closing: "Thanks {{patient_name}}, our front desk will follow up with you shortly.", outcome_tag: "faq_handled", position: { x: 420, y: 750 } },
    ],
    edges: [
      { from: "start", to: "collect_intake" },
      { from: "collect_intake", to: "check_availability" },
    ],
  };
}

export function nodeIds(flow: WorkflowFlowJson): string[] {
  return flow.nodes.map((n) => n.id);
}

/** Where a node points next, uniformly across kinds — `start`/`conversation`
 * via the flow's top-level `edges`, everything else via a field on the node
 * itself. Returns null for `decision` (multiple branches, no single next)
 * and `end` (terminal). */
export function getNodeTarget(flow: WorkflowFlowJson, node: FlowNode): string | null {
  if (node.kind === "start" || node.kind === "conversation") {
    return flow.edges.find((e) => e.from === node.id)?.to ?? null;
  }
  if (node.kind === "knowledge") return node.fallback;
  if (node.kind === "action" || node.kind === "transfer") return node.to;
  if (node.kind === "lookup") return node.to;
  return null;
}

/** Sets a node's single outgoing target — writes to `edges` for start/
 * conversation nodes, or the node's own field otherwise. Returns a new flow
 * (immutable update, for React state). */
export function setNodeTarget(flow: WorkflowFlowJson, nodeId: string, target: string): WorkflowFlowJson {
  const node = flow.nodes.find((n) => n.id === nodeId);
  if (!node) return flow;

  if (node.kind === "start" || node.kind === "conversation") {
    const edges = flow.edges.filter((e) => e.from !== nodeId);
    edges.push({ from: nodeId, to: target });
    return { ...flow, edges };
  }
  const nodes = flow.nodes.map((n) => {
    if (n.id !== nodeId) return n;
    if (n.kind === "knowledge") return { ...n, fallback: target };
    if (n.kind === "action" || n.kind === "transfer" || n.kind === "lookup") return { ...n, to: target };
    return n;
  });
  return { ...flow, nodes };
}

export interface DisplayEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
}

function branchLabel(when: DecisionWhen): string {
  if (when === "default") return "default";
  if ("intent" in when) return `intent: ${when.intent}`;
  return `${when.var} = ${JSON.stringify(when.eq)}`;
}

/** All connections in the graph, computed from data — both the explicit
 * `edges` array and the node-internal targets (decision branches, knowledge
 * fallback, action/transfer `to`) — so the canvas shows the whole graph even
 * though only start/conversation nodes are backed by real `edges` rows. */
export function computeDisplayEdges(flow: WorkflowFlowJson): DisplayEdge[] {
  const edges: DisplayEdge[] = flow.edges.map((e) => ({
    id: `edge:${e.from}->${e.to}`,
    source: e.from,
    target: e.to,
  }));

  for (const n of flow.nodes) {
    if (n.kind === "decision") {
      n.branches.forEach((b, i) => {
        edges.push({ id: `${n.id}:branch${i}`, source: n.id, target: b.to, label: branchLabel(b.when) });
      });
    } else if (n.kind === "knowledge") {
      edges.push({ id: `${n.id}:fallback`, source: n.id, target: n.fallback, label: "fallback" });
    } else if (n.kind === "action") {
      edges.push({ id: `${n.id}:to`, source: n.id, target: n.to });
    } else if (n.kind === "transfer") {
      edges.push({ id: `${n.id}:to`, source: n.id, target: n.to });
    } else if (n.kind === "lookup") {
      edges.push({ id: `${n.id}:to`, source: n.id, target: n.to, label: "success" });
      edges.push({ id: `${n.id}:on_error`, source: n.id, target: n.on_error, label: "error" });
    }
  }
  return edges;
}

/** Simple BFS-leveled auto-layout for nodes missing a real position (all at
 * origin) — groups nodes by hop-distance from `start`, spreads each level
 * horizontally. Not a full graph-layout algorithm (no edge-crossing
 * minimization), just enough that a freshly-created or template flow
 * doesn't render as a pile of overlapping cards. */
export function autoLayout(flow: WorkflowFlowJson): Map<string, FlowPosition> {
  const positions = new Map<string, FlowPosition>();
  const adjacency = new Map<string, string[]>();
  for (const n of flow.nodes) adjacency.set(n.id, []);
  for (const e of flow.edges) adjacency.get(e.from)?.push(e.to);
  for (const n of flow.nodes) {
    const target = getNodeTarget(flow, n);
    if (target) adjacency.get(n.id)?.push(target);
    if (n.kind === "decision") n.branches.forEach((b) => adjacency.get(n.id)?.push(b.to));
  }

  const start = flow.nodes.find((n) => n.kind === "start");
  const levels: string[][] = [];
  const visited = new Set<string>();
  if (start) {
    let frontier = [start.id];
    visited.add(start.id);
    while (frontier.length > 0) {
      levels.push(frontier);
      const next: string[] = [];
      for (const id of frontier) {
        for (const nxt of adjacency.get(id) ?? []) {
          if (!visited.has(nxt)) {
            visited.add(nxt);
            next.push(nxt);
          }
        }
      }
      frontier = next;
    }
  }
  for (const n of flow.nodes) {
    if (!visited.has(n.id)) levels.push([n.id]); // unreachable nodes still get placed somewhere
  }

  levels.forEach((level, depth) => {
    const width = level.length * 220;
    level.forEach((id, i) => {
      positions.set(id, { x: i * 220 - width / 2 + 110, y: depth * 160 });
    });
  });
  return positions;
}

export function needsAutoLayout(flow: WorkflowFlowJson): boolean {
  return flow.nodes.every((n) => n.position.x === 0 && n.position.y === 0) && flow.nodes.length > 1;
}

// -- Blank node factories, used by the palette's "add node" buttons --------

export function blankConversationNode(id: string, position: FlowPosition): ConversationNode {
  return { id, kind: "conversation", objective: "", collect: [], position };
}

export function blankDecisionNode(id: string, position: FlowPosition, fallbackTarget: string): DecisionNode {
  return { id, kind: "decision", branches: [{ when: "default", to: fallbackTarget }], position };
}

export function blankKnowledgeNode(id: string, position: FlowPosition, fallbackTarget: string): KnowledgeNode {
  return { id, kind: "knowledge", collections: [], fallback: fallbackTarget, position };
}

export function blankActionNode(id: string, position: FlowPosition, target: string): ActionNode {
  return { id, kind: "action", action: {}, to: target, position };
}

export function blankLookupNode(id: string, position: FlowPosition, target: string): LookupNode {
  return {
    id,
    kind: "lookup",
    connector_id: "",
    request_template: {},
    response_mapping: {},
    to: target,
    on_error: target,
    timeout_seconds: 3,
    position,
  };
}

export function blankTransferNode(id: string, position: FlowPosition, target: string): TransferNode {
  return { id, kind: "transfer", number: "", to: target, position };
}

export function blankEndNode(id: string, position: FlowPosition): EndNode {
  return { id, kind: "end", closing: "Thanks, goodbye!", outcome_tag: "completed", position };
}

export type { StartNode, FlowEdge };
