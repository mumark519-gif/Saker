import type { ButtonHTMLAttributes, ReactNode } from "react";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "ghost" | "danger";
  children: ReactNode;
};

export function Button({ variant = "ghost", className = "", children, ...rest }: Props) {
  const cls = variant === "primary" ? "primary" : variant === "danger" ? "danger" : "ghost";
  return (
    <button className={`${cls} ${className}`.trim()} {...rest}>
      {children}
    </button>
  );
}
