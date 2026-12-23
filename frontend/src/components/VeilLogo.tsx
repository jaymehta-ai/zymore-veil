import React from "react";

interface VeilLogoProps {
  size?: number;
  className?: string;
}

export const VeilLogo: React.FC<VeilLogoProps> = ({ size = 22, className = "" }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 64 64"
    fill="none"
    className={className}
    aria-label="Veil Logo"
  >
    <rect
      x="4"
      y="4"
      width="56"
      height="56"
      rx="16"
      fill="currentColor"
      fillOpacity="0.1"
      stroke="currentColor"
      strokeOpacity="0.22"
      strokeWidth="2.5"
    />
    <rect x="20" y="21" width="8.5" height="22" rx="4.25" fill="currentColor" />
    <rect x="35.5" y="21" width="8.5" height="22" rx="4.25" fill="currentColor" />
  </svg>
);
