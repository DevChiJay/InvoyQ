import type { Metadata } from "next";
import { Suspense } from "react";
import { noIndex } from "@/lib/seo";
import { PayClient, PayShell } from "./pay-client";
import { Skeleton } from "@/components/ui/skeleton";

// Generic on purpose: link previews and browser history show no business, client or amount.
export const metadata: Metadata = {
  title: "Pay invoice",
  description: "View and pay this invoice securely.",
  openGraph: { title: "Pay invoice", description: "View and pay this invoice securely.", images: [] },
  referrer: "no-referrer",
  ...noIndex,
};

export default async function PayPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <Suspense
      fallback={
        <PayShell>
          <Skeleton className="h-96 w-full rounded-lg" />
        </PayShell>
      }
    >
      <PayClient token={token} />
    </Suspense>
  );
}
