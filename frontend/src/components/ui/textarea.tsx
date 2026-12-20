import * as React from "react"

import { cn } from "@/lib/utils"

function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "border-line-strong placeholder:text-fg-subtle focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background aria-invalid:border-danger flex field-sizing-content min-h-24 w-full rounded-md border bg-surface px-3 py-3 text-base transition-[color,box-shadow] outline-none disabled:cursor-not-allowed disabled:text-fg-disabled",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
