"use client";

import { CalendarOff, Globe, KeyRound, Phone, Plug, ScrollText, ShieldCheck, UserCog, Zap } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { useRole } from "@/components/nav/role-context";
import { PageHeader } from "@/components/page-header";
import { ApiKeysTable } from "@/components/settings/api-keys-table";
import { AuditLogTable } from "@/components/settings/audit-log-table";
import { AutomationsTable } from "@/components/settings/automations-table";
import { ConnectorsTable } from "@/components/settings/connectors-table";
import { DomainAllowlistForm } from "@/components/settings/domain-allowlist-form";
import { HolidaysForm } from "@/components/settings/holidays-form";
import { PhoneNumbersTable } from "@/components/settings/phone-numbers-table";
import { TenantProfileForm } from "@/components/settings/tenant-profile-form";
import { UsersTable } from "@/components/settings/users-table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

function SettingsTabs() {
  const role = useRole();
  const router = useRouter();
  const searchParams = useSearchParams();
  // Roles table (phase-3 doc §3): "admin: all but billing/users" — hide the
  // tab for admins; the backend's own owner-only check is the real gate.
  const canManageUsers = role === "owner";

  const tab = searchParams.get("tab") ?? "profile";
  const validTab =
    (tab === "users" || tab === "phone-numbers" || tab === "audit-log") && !canManageUsers
      ? "profile"
      : tab;

  return (
    <Tabs
      value={validTab}
      onValueChange={(v) => {
        if (!v) return;
        router.push(`/settings?tab=${v}`, { scroll: false });
      }}
    >
      <TabsList variant="line" className="mb-2 flex-wrap border-b">
        <TabsTrigger value="profile">
          <ShieldCheck data-icon="inline-start" /> Profile
        </TabsTrigger>
        {canManageUsers && (
          <TabsTrigger value="users">
            <UserCog data-icon="inline-start" /> Users & roles
          </TabsTrigger>
        )}
        <TabsTrigger value="api-keys">
          <KeyRound data-icon="inline-start" /> API keys
        </TabsTrigger>
        <TabsTrigger value="allowlist">
          <Globe data-icon="inline-start" /> Embed domains
        </TabsTrigger>
        {canManageUsers && (
          <TabsTrigger value="phone-numbers">
            <Phone data-icon="inline-start" /> Phone numbers
          </TabsTrigger>
        )}
        <TabsTrigger value="holidays">
          <CalendarOff data-icon="inline-start" /> Holidays
        </TabsTrigger>
        <TabsTrigger value="connectors">
          <Plug data-icon="inline-start" /> Connectors
        </TabsTrigger>
        <TabsTrigger value="automations">
          <Zap data-icon="inline-start" /> Automations
        </TabsTrigger>
        {canManageUsers && (
          <TabsTrigger value="audit-log">
            <ScrollText data-icon="inline-start" /> Audit log
          </TabsTrigger>
        )}
      </TabsList>
      <TabsContent value="profile" className="pt-4">
        <TenantProfileForm />
      </TabsContent>
      {canManageUsers && (
        <TabsContent value="users" className="pt-4">
          <UsersTable />
        </TabsContent>
      )}
      <TabsContent value="api-keys" className="pt-4">
        <ApiKeysTable />
      </TabsContent>
      <TabsContent value="allowlist" className="pt-4">
        <DomainAllowlistForm />
      </TabsContent>
      {canManageUsers && (
        <TabsContent value="phone-numbers" className="pt-4">
          <PhoneNumbersTable />
        </TabsContent>
      )}
      <TabsContent value="holidays" className="pt-4">
        <HolidaysForm />
      </TabsContent>
      <TabsContent value="connectors" className="pt-4">
        <ConnectorsTable />
      </TabsContent>
      <TabsContent value="automations" className="pt-4">
        <AutomationsTable />
      </TabsContent>
      {canManageUsers && (
        <TabsContent value="audit-log" className="pt-4">
          <AuditLogTable />
        </TabsContent>
      )}
    </Tabs>
  );
}

export default function SettingsPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Settings" description="Workspace profile, team access, keys and domains." />
      <Suspense>
        <SettingsTabs />
      </Suspense>
    </div>
  );
}
