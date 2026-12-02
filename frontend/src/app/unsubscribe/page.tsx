import type { Metadata } from 'next'
import { Suspense } from 'react'
import { Loader2 } from 'lucide-react'
import { noIndex } from '@/lib/seo'
import UnsubscribeClient from './unsubscribe-client'

export const metadata: Metadata = { title: 'Unsubscribe', ...noIndex }

// Footer link target. Opting out takes a click here, so mail scanners that open links change nothing.
export default function UnsubscribePage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-background p-4">
          <Loader2 className="h-6 w-6 animate-spin text-primary" />
        </div>
      }
    >
      <UnsubscribeClient />
    </Suspense>
  )
}
