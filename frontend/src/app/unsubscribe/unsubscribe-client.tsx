'use client'

import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { useState } from 'react'
import { Loader2, MailX, XCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export default function UnsubscribeClient() {
  const router = useRouter()
  const token = useSearchParams().get('token')
  const [status, setStatus] = useState<'idle' | 'sending' | 'invalid' | 'error'>(token ? 'idle' : 'invalid')

  const confirm = async () => {
    if (!token) return
    setStatus('sending')
    try {
      const response = await fetch(
        `${API_URL}/v1/growth/unsubscribe?token=${encodeURIComponent(token)}`,
        { method: 'POST' }
      )
      if (response.ok) {
        router.replace('/unsubscribed')
      } else {
        setStatus(response.status === 400 ? 'invalid' : 'error')
      }
    } catch {
      setStatus('error')
    }
  }

  if (status === 'invalid') {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background p-4">
        <Card className="w-full max-w-md">
          <CardHeader className="text-center">
            <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-destructive/10">
              <XCircle className="h-6 w-6 text-destructive" />
            </div>
            <CardTitle as="h1">This link isn&apos;t valid</CardTitle>
            <CardDescription>
              It may have been cut off when it was copied. Try the link in the email again.
            </CardDescription>
          </CardHeader>
          <CardFooter>
            <Button asChild variant="outline" className="w-full">
              <Link href="/">Go to InvoyQ</Link>
            </Button>
          </CardFooter>
        </Card>
      </div>
    )
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-4">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-accent">
            <MailX className="h-6 w-6 text-primary" />
          </div>
          <CardTitle as="h1">Stop these emails?</CardTitle>
          <CardDescription>We&apos;ll stop sending you getting-started emails.</CardDescription>
        </CardHeader>
        <CardContent className="text-center">
          <p className="text-sm text-muted-foreground">
            You&apos;ll still get emails about your account, like email verification and password resets.
          </p>
          {status === 'error' && (
            <p className="pt-3 text-sm text-destructive">Something went wrong. Please try again.</p>
          )}
        </CardContent>
        <CardFooter>
          <Button onClick={confirm} disabled={status === 'sending'} className="w-full">
            {status === 'sending' && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Stop these emails
          </Button>
        </CardFooter>
      </Card>
    </div>
  )
}
