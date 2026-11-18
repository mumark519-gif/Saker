import type { ButtonHTMLAttributes, ReactNode } from "react";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  active?: boolean;
  label: string;
  children: ReactNode;
  size?: "sm" | "md";
};

export function IconButton({ active, label, children, size = "md", className = "", ...rest }: Props) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`k-icon-btn ${size} ${active ? "active" : ""} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}
