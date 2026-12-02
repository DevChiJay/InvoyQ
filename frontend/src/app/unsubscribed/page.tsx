import type { Metadata } from 'next'
import Link from 'next/link'
import { MailX } from 'lucide-react'
import { noIndex } from '@/lib/seo'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'

export const metadata: Metadata = { title: 'Unsubscribed', ...noIndex }

export default function UnsubscribedPage() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-4">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-accent">
            <MailX className="h-6 w-6 text-primary" />
          </div>
          <CardTitle as="h1">You&apos;re unsubscribed</CardTitle>
          <CardDescription>We won&apos;t send you any more getting-started emails.</CardDescription>
        </CardHeader>
        <CardContent className="text-center">
          <p className="text-sm text-muted-foreground">
            You&apos;ll still get emails about your account, like email verification and password resets.
          </p>
        </CardContent>
        <CardFooter>
          <Button asChild className="w-full">
            <Link href="/">Go to InvoyQ</Link>
          </Button>
        </CardFooter>
      </Card>
    </div>
  )
}
