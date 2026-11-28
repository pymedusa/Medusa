import type { ButtonHTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "cn";
const button = cva("button", {
  variants: { variant: { primary: "", secondary: "secondary", danger: "danger" } },
  defaultVariants: { variant: "primary" },
});
export function Button({
  className,
  variant,
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof button>) {
  return <button type={type} className={cn(button({ variant }), className)} {...props} />;
}
