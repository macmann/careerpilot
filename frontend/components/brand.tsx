import Image from "next/image";

export function BrandIcon({ size = 40 }: { size?: number }) {
  return <Image src="/brand/orbital-mark.png" width={size} height={size} alt="" unoptimized className="brand-icon" />;
}

export function Brand({ variant = "compact" }: { variant?: "compact" | "full" }) {
  if (variant === "full") {
    return <span className="brand-lockup" role="img" aria-label="JobRovo, AI Career Agent" />;
  }
  return <span className="brand"><BrandIcon /><span className="sidebar-text">JobRovo</span></span>;
}
