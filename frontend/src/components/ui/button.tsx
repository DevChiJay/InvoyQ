import * as React from "react"
import { Slot } from "@radix-ui/react-slot"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

const buttonVariants = cva(
  // v1.4: 15px/600 label, 10px radius, 40px tall on web (control-sm), focus = 2px ring with a 2px gap.
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md text-[15px] leading-5 font-semibold transition-colors disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg:not([class*='size-'])]:size-4 shrink-0 [&_svg]:shrink-0 outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background aria-invalid:ring-destructive/20 dark:aria-invalid:ring-destructive/40 aria-invalid:border-destructive",
  {
    variants: {
      variant: {
        default:
          "bg-primary text-primary-foreground hover:bg-accent-pressed active:bg-accent-pressed disabled:bg-surface-sunken disabled:text-fg-disabled disabled:opacity-100",
        destructive:
          "bg-danger text-on-danger hover:bg-danger-pressed active:bg-danger-pressed",
        outline:
          "border border-line-strong bg-surface text-fg hover:bg-surface-sunken active:bg-accent-soft",
        secondary:
          "bg-secondary text-secondary-foreground hover:bg-accent-soft hover:text-accent-fg",
        ghost:
          "text-fg hover:bg-accent-soft hover:text-accent-fg",
        // Soft AI action (sidebar "Extract from chat"): ai-soft fill, ai-line border.
        ai: "border border-ai-line bg-ai-soft text-accent-fg hover:bg-accent-soft",
        link: "text-accent-fg underline-offset-4 hover:underline",
      },
      size: {
        default: "h-10 px-4",
        sm: "h-8 gap-1.5 px-3 text-sm has-[>svg]:px-2.5",
        lg: "h-12 px-6 has-[>svg]:px-4",
        icon: "size-10",
        "icon-sm": "size-8",
        "icon-lg": "size-12",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot : "button"

  return (
    <Comp
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
