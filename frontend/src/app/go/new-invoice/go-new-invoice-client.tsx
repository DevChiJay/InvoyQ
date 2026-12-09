'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect } from 'react'
import { Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'

const APP_LINK = 'invoyq://invoices/create'
const WEB_PATH = '/dashboard/invoices/new'
const FALLBACK_MS = 1500

export default function GoNewInvoiceClient() {
  const router = useRouter()

  useEffect(() => {
    const isPhone = /iPhone|iPad|iPod|Android/i.test(navigator.userAgent)
    if (!isPhone) {
      router.replace(WEB_PATH)
      return
    }
    // Try the app; if it doesn't take over (not installed), continue on the web.
    window.location.href = APP_LINK
    const timer = window.setTimeout(() => {
      if (document.visibilityState === 'visible') router.replace(WEB_PATH)
    }, FALLBACK_MS)
    return () => window.clearTimeout(timer)
  }, [router])

  return (
    <div className="min-h-screen flex flex-col items-center justify-center gap-4 bg-background p-4 text-center">
      <Loader2 className="h-6 w-6 animate-spin text-primary" />
      <p className="text-sm text-muted-foreground">Opening InvoyQ…</p>
      <Button asChild variant="outline">
        <Link href={WEB_PATH}>Continue on the web</Link>
      </Button>
    </div>
  )
}
