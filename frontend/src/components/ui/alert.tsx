import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

const alertVariants = cva(
  // v1.4 banners: 10px radius, soft fill + line border, 12/16 padding, icon in the status colour.
  "relative w-full rounded-md border px-4 py-3 [&>svg~*]:pl-7 [&>svg+div]:translate-y-[-3px] [&>svg]:absolute [&>svg]:left-4 [&>svg]:top-3.5 [&>svg]:size-5 [&>svg]:text-foreground",
  {
    variants: {
      variant: {
        default: "border-line bg-surface text-foreground",
        destructive:
          "border-danger-line bg-danger-soft text-danger-fg [&>svg]:text-danger",
        warning:
          "border-warning-line bg-warning-soft text-warning-fg [&>svg]:text-warning-icon",
        info: "border-info-line bg-info-soft text-info-fg [&>svg]:text-info",
        success:
          "border-success-line bg-success-soft text-success-fg [&>svg]:text-success-icon",
        ai: "border-ai-line bg-ai-soft text-fg [&>svg]:text-ai-mark",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
)

const Alert = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement> & VariantProps<typeof alertVariants>
>(({ className, variant, ...props }, ref) => (
  <div
    ref={ref}
    role="alert"
    className={cn(alertVariants({ variant }), className)}
    {...props}
  />
))
Alert.displayName = "Alert"

const AlertTitle = React.forwardRef<
  HTMLParagraphElement,
  React.HTMLAttributes<HTMLHeadingElement>
>(({ className, ...props }, ref) => (
  <h5
    ref={ref}
    className={cn("mb-1 font-medium leading-none tracking-tight", className)}
    {...props}
  />
))
AlertTitle.displayName = "AlertTitle"

const AlertDescription = React.forwardRef<
  HTMLParagraphElement,
  React.HTMLAttributes<HTMLParagraphElement>
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn("text-sm [&_p]:leading-relaxed", className)}
    {...props}
  />
))
AlertDescription.displayName = "AlertDescription"

export { Alert, AlertTitle, AlertDescription }
