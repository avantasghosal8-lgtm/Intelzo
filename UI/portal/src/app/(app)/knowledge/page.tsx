"use client";

import {
  BookOpen,
  FileSpreadsheet,
  FileText,
  Loader2,
  Plus,
  Search,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useAskKb,
  useCreateKbCollection,
  useDeleteKbCollection,
  useDeleteKbDocument,
  useKbCollections,
  useKbDocuments,
  useUploadKbDocument,
} from "@/hooks/use-knowledge-base";
import { ApiError } from "@/lib/api-client";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { KbDocument } from "@/types/api";

const ALLOWED_EXTENSIONS = [".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx"];

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function DocStatusBadge({ doc }: { doc: KbDocument }) {
  if (doc.status === "ready") {
    return (
      <Badge variant="secondary" className="gap-1 text-[11px]">
        {doc.chunk_count} chunk{doc.chunk_count === 1 ? "" : "s"}
      </Badge>
    );
  }
  if (doc.status === "processing") {
    return (
      <Badge variant="outline" className="gap-1 text-[11px]">
        <Loader2 className="size-3 animate-spin" /> Processing
      </Badge>
    );
  }
  return (
    <Badge variant="destructive" className="text-[11px]" title={doc.error ?? undefined}>
      Failed
    </Badge>
  );
}

function NewCollectionDialog() {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const createMutation = useCreateKbCollection();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await createMutation.mutateAsync({ name });
      toast.success("Collection created");
      setOpen(false);
      setName("");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Failed to create collection");
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm"><Plus data-icon="inline-start" /> New collection</Button>} />
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>New collection</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label>Name</Label>
            <Input
              required
              autoFocus
              placeholder="e.g. Menu & Pricing"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <DialogFooter>
            <Button type="submit" disabled={createMutation.isPending}>
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function UploadDropzone({ collectionId }: { collectionId: string }) {
  const [dragOver, setDragOver] = useState(false);
  const uploadMutation = useUploadKbDocument();
  const inputRef = useRef<HTMLInputElement>(null);

  async function handleFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    for (const file of Array.from(files)) {
      try {
        await uploadMutation.mutateAsync({ collectionId, file });
      } catch (err) {
        toast.error(`${file.name}: ${err instanceof ApiError ? err.detail : "Upload failed"}`);
      }
    }
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragOver(false);
        handleFiles(e.dataTransfer.files);
      }}
      onClick={() => inputRef.current?.click()}
      className={cn(
        "flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed p-6 text-center transition-colors",
        dragOver ? "border-primary bg-primary/5" : "hover:border-ring/40",
      )}
    >
      <input
        ref={inputRef}
        type="file"
        multiple
        accept={ALLOWED_EXTENSIONS.join(",")}
        className="hidden"
        onChange={(e) => handleFiles(e.target.files)}
      />
      {uploadMutation.isPending ? (
        <Loader2 className="size-5 animate-spin text-primary" />
      ) : (
        <Upload className="size-5 text-muted-foreground" />
      )}
      <p className="text-sm font-medium">Drop files here or click to upload</p>
      <p className="text-xs text-muted-foreground">
        {ALLOWED_EXTENSIONS.join(", ")} · up to 20 MB each
      </p>
    </div>
  );
}

function DocumentsTab({ collectionId }: { collectionId: string }) {
  const { data: documents, isLoading } = useKbDocuments(collectionId);
  const deleteMutation = useDeleteKbDocument();

  return (
    <div className="space-y-4">
      <UploadDropzone collectionId={collectionId} />

      {isLoading || !documents ? (
        <Skeleton className="h-40 w-full" />
      ) : documents.length === 0 ? (
        <EmptyState
          icon={FileText}
          title="No documents in this collection"
          description="Upload a PDF, Word doc, spreadsheet, or plain text file to get started."
        />
      ) : (
        <div className="divide-y rounded-xl border bg-card">
          {documents.map((doc) => (
            <div key={doc.id} className="flex items-center gap-3 px-4 py-3">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-primary/10">
                {doc.mime === ".xlsx" || doc.mime === ".csv" ? (
                  <FileSpreadsheet className="size-4 text-primary" />
                ) : (
                  <FileText className="size-4 text-primary" />
                )}
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-[13px] font-medium">{doc.title}</div>
                <div className="text-xs text-muted-foreground">
                  {formatBytes(doc.size_bytes)} · uploaded {formatRelative(doc.created_at)}
                  {doc.status === "failed" && doc.error && (
                    <span className="text-destructive"> · {doc.error}</span>
                  )}
                </div>
              </div>
              <DocStatusBadge doc={doc} />
              <ConfirmDialog
                trigger={
                  <Button size="icon-sm" variant="ghost" aria-label="Delete document">
                    <Trash2 className="size-3.5" />
                  </Button>
                }
                title="Delete this document?"
                description={`"${doc.title}" and its chunks will be removed from search.`}
                confirmLabel="Delete"
                onConfirm={async () => {
                  try {
                    await deleteMutation.mutateAsync(doc.id);
                  } catch (err) {
                    toast.error(err instanceof Error ? err.message : "Failed to delete");
                    throw err;
                  }
                }}
              />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AskTab({ collectionId }: { collectionId: string }) {
  const [query, setQuery] = useState("");
  const askMutation = useAskKb();

  async function handleAsk() {
    if (!query.trim()) return;
    try {
      await askMutation.mutateAsync({ query, collection_ids: [collectionId] });
    } catch (err) {
      toast.error(err instanceof ApiError ? err.detail : "Search failed");
    }
  }

  const result = askMutation.data;

  return (
    <div className="space-y-4">
      <div className="flex gap-2">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleAsk()}
            placeholder="Ask a question your agent should be able to answer…"
            className="pl-8"
          />
        </div>
        <Button onClick={handleAsk} disabled={askMutation.isPending || !query.trim()}>
          {askMutation.isPending ? <Loader2 className="animate-spin" /> : "Ask"}
        </Button>
      </div>

      {result && (
        <div className="space-y-3">
          {result.answer_available ? (
            <div className="rounded-xl border bg-primary/5 p-4">
              <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-primary">
                <Sparkles className="size-3.5" /> Composed answer
              </div>
              <p className="whitespace-pre-line text-sm leading-relaxed">{result.answer}</p>
            </div>
          ) : (
            <div className="rounded-xl border border-dashed bg-muted/30 p-3 text-xs text-muted-foreground">
              Composed answers need Sarvam configured (<code>SARVAM_API_KEY</code> in{" "}
              <code>Backend/api/.env.local</code>) — showing the raw matches below instead.
            </div>
          )}

          {result.sources.length > 0 && (
            <div className="space-y-2">
              <span className="text-xs font-medium text-muted-foreground">
                {result.sources.length} matching passage{result.sources.length === 1 ? "" : "s"}
              </span>
              {result.sources.map((s) => (
                <div key={s.chunk_id} className="rounded-lg border bg-card p-3">
                  <div className="mb-1 flex items-center justify-between text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">{s.document_title}</span>
                    <span>rank {s.rank.toFixed(3)}</span>
                  </div>
                  <p className="text-[13px] leading-relaxed text-muted-foreground">{s.text}</p>
                </div>
              ))}
            </div>
          )}

          {result.sources.length === 0 && !result.answer_available && (
            <p className="text-sm text-muted-foreground">No matching passages found.</p>
          )}
        </div>
      )}
    </div>
  );
}

export default function KnowledgePage() {
  const { data: collections, isLoading } = useKbCollections();
  const deleteCollectionMutation = useDeleteKbCollection();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    if (collections && collections.length > 0 && !selectedId) {
      setSelectedId(collections[0].id);
    }
  }, [collections, selectedId]);

  const selected = collections?.find((c) => c.id === selectedId) ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Knowledge"
        description="Documents your agent can answer questions from — menus, price lists, FAQs, policies."
        actions={<NewCollectionDialog />}
      />

      {isLoading || !collections ? (
        <Skeleton className="h-64 w-full" />
      ) : collections.length === 0 ? (
        <EmptyState
          icon={BookOpen}
          title="No collections yet"
          description="Create a collection, then upload documents your agent should know about."
          action={<NewCollectionDialog />}
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[220px_1fr]">
          <div className="space-y-1">
            {collections.map((c) => (
              <div key={c.id} className="group flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setSelectedId(c.id)}
                  className={cn(
                    "flex flex-1 items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] font-medium transition-colors",
                    c.id === selectedId
                      ? "bg-primary/10 text-primary"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground",
                  )}
                >
                  <span className="truncate">{c.name}</span>
                  <Badge variant="outline" className="shrink-0 text-[10px]">
                    {c.document_count}
                  </Badge>
                </button>
                <ConfirmDialog
                  trigger={
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      aria-label="Delete collection"
                      className="opacity-0 group-hover:opacity-100"
                    >
                      <Trash2 className="size-3" />
                    </Button>
                  }
                  title="Delete this collection?"
                  description={`"${c.name}" and all ${c.document_count} document(s) in it will be deleted.`}
                  confirmLabel="Delete"
                  onConfirm={async () => {
                    try {
                      await deleteCollectionMutation.mutateAsync(c.id);
                      if (selectedId === c.id) setSelectedId(null);
                    } catch (err) {
                      toast.error(err instanceof Error ? err.message : "Failed to delete");
                      throw err;
                    }
                  }}
                />
              </div>
            ))}
          </div>

          <div>
            {selected ? (
              <Tabs defaultValue="documents">
                <TabsList>
                  <TabsTrigger value="documents">Documents</TabsTrigger>
                  <TabsTrigger value="ask">Ask your knowledge</TabsTrigger>
                </TabsList>
                <TabsContent value="documents" className="pt-4">
                  <DocumentsTab collectionId={selected.id} />
                </TabsContent>
                <TabsContent value="ask" className="pt-4">
                  <AskTab collectionId={selected.id} />
                </TabsContent>
              </Tabs>
            ) : (
              <EmptyState icon={BookOpen} title="Select a collection" description="Pick a collection on the left." />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
