import type { Metadata } from 'next'
import { noIndex } from '@/lib/seo'
import GoNewInvoiceClient from './go-new-invoice-client'

export const metadata: Metadata = { title: 'Create an invoice', ...noIndex }

// Target of the "Create an invoice" button in emails: opens the app on a phone, the web app elsewhere.
export default function GoNewInvoicePage() {
  return <GoNewInvoiceClient />
}
